"""The Builder's form schema and its "Would it enter now?" read: the schema is the engine's own tables, and a
decision now is paper's, on a read-only snapshot, writing nothing."""

from __future__ import annotations

import inspect

import pytest
from cherrypick.core import signals
from market import CALENDAR
from test_paper_loop import DAY, at, world

from cherrypick.automations import arms as arms_mod
from cherrypick.automations import builderform, drafts, enrollment, gates, sizing


def test_the_schema_is_the_engines_own_tables():
    s = builderform.schema()
    assert s["blocks"] == {b: list(k) for b, k in enrollment.BLOCKS.items()}
    assert {g["gate"] for g in s["gates"]} == set(gates.REGISTRY)
    assert set(s["strike_rules"]) == set(arms_mod.STRIKE_KEYS)
    assert all(s["strike_rules"][k]["keys"] == dict(v) for k, v in arms_mod.STRIKE_KEYS.items())
    assert set(s["expiry"]) == set(arms_mod.EXPIRY_KEYS)
    # Every flag is a key some expiry kind takes, and the check refuses anything but true or false.
    assert s["expiry_flags"] == list(arms_mod.EXPIRY_FLAGS) == ["monthly"]
    for f in s["expiry_flags"]:
        kinds = [k for k, keys in arms_mod.EXPIRY_KEYS.items() if f in keys]
        assert kinds
        for k in kinds:
            rule = {"kind": k, **{x: 1 for x, req in arms_mod.EXPIRY_KEYS[k].items() if req}}
            assert arms_mod._expiry_problems("x", {**rule, f: "true"}) == [f"x.{f}: true or false"]
            assert arms_mod._expiry_problems("x", {**rule, f: True}) == []
    assert set(s["exits"]) == arms_mod.EXIT_KEYS and set(s["limits"]) == arms_mod.LIMIT_KEYS
    assert set(s["sizes"]) == set(sizing.SIZE_KEYS)
    assert set(s["signals"]) == set(signals.KINDS)
    assert "at" in s["signals"]["gap"] and "at" not in s["signals"]["change"]  # core's optional keys too
    # A candle offers every pattern's own keys, and says which pattern takes which.
    assert {"penetration", "body_pct", "shadow_ratio"} <= set(s["signals"]["candle"])
    assert s["candle_params"] == {p: sorted(params) for p, params in signals.CANDLES.items()}
    assert s["candle_params"]["morning_doji_star"] == ["body_pct", "penetration"]
    pen = {"type": "number", "min": 0, "max": 1, "required": False}  # a fraction, typed as one
    assert s["types"]["signals"]["kinds"]["candle"]["penetration"] == pen
    # An `only_when` filter may read bars of its own width; the trigger's signal takes no such key.
    assert s["filter_rules"] == ["bar_minutes"] and "bar_minutes" not in s["signal_rules"]
    assert set(s["words"]["filter_rules"]) == set(s["filter_rules"])
    assert s["types"]["signals"]["filter_rules"]["bar_minutes"]["type"] == "int"
    # Any indicator may be read some bars back; a run may compare a price other than the close.
    assert s["source_rules"] == ["ago"] and set(s["words"]["source_rules"]) == {"ago"}
    assert s["types"]["signals"]["source_rules"]["ago"] == {"type": "int", "min": 1, "required": False}
    assert s["sources"]["ibs"] == [] and "ibs" in s["words"]["sources"]
    price = s["types"]["signals"]["kinds"]["consecutive"]["price"]
    assert (price["options"], price["default"]) == (["close", "open", "high", "low"], "close")


def test_each_event_label_is_named_with_when_it_falls_and_its_next_rule_day():
    from datetime import date

    from cherrypick.automations import events

    about = builderform.schema(today=date(2026, 11, 18))["event_about"]
    assert set(about) == set(builderform.schema()["event_labels"]) == set(events.ABOUT)
    assert all(a["name"] and a["when"] for a in about.values())
    # A rule label's next day is the rule's own, counted from today inclusive.
    assert about["VIXExpiry"]["next"] == "2026-11-18"
    assert about["OPEX"]["next"] == "2026-11-20"
    assert about["MonthEnd"]["next"] == "2026-11-30"
    assert about["TripleWitching"]["next"] == "2026-12-18"
    assert about["FirstWeekly"]["next"] == "2026-12-04"
    # A symbol's own dates have no next day without a symbol.
    assert about["Earnings"]["next"] is None and about["ExDividend"]["next"] is None


def test_a_next_event_day_stops_where_the_calendar_stops_speaking():
    from datetime import date

    from cherrypick.automations import events

    cal = events.EventCalendar({"PPI": ["2026-12-11"]}, {"PPI": [["2026-11-01", "2026-11-30"]]})
    assert events.next_day(cal, "PPI", date(2026, 11, 18)) is None  # December is not covered
    cal = events.EventCalendar({"PPI": ["2026-12-11"]}, {"PPI": [["2026-11-01", "2026-12-31"]]})
    assert events.next_day(cal, "PPI", date(2026, 11, 18)) == "2026-12-11"


def test_each_gate_lists_its_functions_parameters_and_the_stage_it_reads():
    by = {g["gate"]: g for g in builderform.schema()["gates"]}
    for name, (_, fn) in gates.REGISTRY.items():
        params = list(inspect.signature(fn).parameters)[1:]
        assert [p["name"] for p in by[name]["params"]] == params
        assert by[name]["stage"] == gates.CORE_STAGE[name]
    gex = {p["name"]: p for p in by["gex_ratio"]["params"]}
    assert gex["strikes"]["required"] is True and gex["mode"] == {
        "name": "mode",
        "required": False,
        "default": "nearest",
    }


def test_every_entry_kind_the_schema_offers_is_one_the_engine_accepts():
    spec = drafts.editable({}, "iron-fly-1000")
    entries = {
        "time": {"kind": "time", "at": "10:30"},
        "orb": {"kind": "orb", "minutes": 30, "direction": "below", "latest": "13:00"},
        "trigger": {
            "kind": "trigger",
            "trigger": {
                "signal": {"kind": "gap", "direction": "up", "pct": 0.5},
                "window": {"open": "09:45", "close": "10:00"},
                "within": None,
            },
            "bar_minutes": 5,
        },
    }
    assert set(entries) == set(builderform.schema()["entry"])
    for kind, entry in entries.items():
        arm, problems = builderform.resolve({}, "my-fly", {**spec, "entry": entry})
        assert problems == [] and arm["entry"]["kind"] == kind


def test_an_unsaved_edit_resolves_and_a_bad_one_names_its_problems():
    spec = drafts.editable({}, "iron-fly-1000")
    arm, problems = builderform.resolve({}, "iron-fly-1000", {**spec, "colour": "red"})
    assert arm is None and any("unknown key 'colour'" in p for p in problems)
    arm, problems = builderform.resolve({}, "iron-fly-1000", None)
    assert problems == [] and arm["name"] == "iron-fly-1000"
    assert builderform.resolve({}, "nothing-here", None)[0] is None
    assert builderform.resolve({}, "Bad Name", None)[1][0].startswith("name:")


def _counts(conn):
    tables = ("automations_decisions", "automations_entries", "automations_positions")
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}


def test_today_is_papers_decision_with_its_legs_and_writes_nothing(tmp_path):
    w = world(tmp_path, keep=())  # the automation is switched off: today still decides it
    before = _counts(w.conn)
    arm = w.arms["iron-fly-1000"]
    assert arm["enabled"] is False
    out = builderform.today(w.config, arm, at(10, 0), conn=w.conn, cache_path=w.cache_path, evts=CALENDAR)
    assert out["state"] == "would_enter" and out["in_window"] is True and out["window"] == ["10:00", "10:04"]
    assert out["entry"]["expiry"] == DAY and len(out["entry"]["legs"]) == 4
    assert out["checks"] and all(c["passed"] for c in out["checks"])
    assert _counts(w.conn) == before
    assert not list(w.replay.glob("*.jsonl"))


def test_today_names_the_check_that_blocks_it(tmp_path):
    w = world(tmp_path, keep=(), spot=6100.0)
    out = builderform.today(
        w.config, w.arms["iron-fly-1000"], at(10, 0), conn=w.conn, cache_path=w.cache_path, evts=CALENDAR
    )
    assert out["state"] == "would_skip" and out["reason"] == "gate:sd_change"
    assert out["checks"][-1]["check"].endswith("sd_change") and out["checks"][-1]["passed"] is False
    assert "entry" not in out
    row = out["checks"][-1]
    assert row["label"] == "Move today in standard deviations" and row["read"] and row["needs"]
    assert out["words"].startswith("Move today in standard deviations was ")


def test_a_check_has_its_reading_and_what_the_engine_never_reached_has_none():
    from cherrypick.automations import daywords

    arm = {
        "name": "mine",
        "weekdays": [0, 2],
        "limits": {"max_open": 2, "per_day": 1},
        "skip_events": {"labels": ["FOMC", "CPI"]},
        "gates": [
            {"gate": "mid_price", "min": 0.5},
            {"gate": "vix_level", "max": 30},
            {"gate": "rsi", "max": 30},
        ],
    }
    read = [
        ("weekday", True, 2),
        ("entry_due", True, 600),
        ("limits", True, None),
        ("expiry", True, "2030-01-04"),
        ("event:FOMC", True, False),
        ("event:CPI", True, "unknown"),
        ("gate:vix_level", False, 34.2),
    ]
    got = daywords.checks(arm, read, held=1, window="10:00–10:04", clock="10:02")
    rows = {r["label"]: (r["read"], r["needs"], r["passed"]) for r in got["checks"]}
    assert rows["Weekday"] == ("Wednesday", "Monday, Wednesday", True)
    assert rows["Entry time"] == ("10:02", "10:00–10:04", True)
    assert rows["Open positions"] == ("1", "fewer than 2", True)
    assert rows["VIX level"] == ("34.2", "30 or less", False)
    assert [r["read"] for r in got["checks"] if r["check"].startswith("event:")] == ["none", "not known"]
    # The engine stopped at the VIX: the two behind it are listed with no reading, in its own order.
    assert [(r["label"], "read" in r) for r in got["rest"]] == [("RSI", False), ("Price of the trade", False)]


def test_outside_its_window_it_says_so_and_lists_every_rule_as_not_reached(tmp_path):
    w = world(tmp_path, keep=())
    arm = w.arms["iron-fly-1000"]
    out = builderform.today(w.config, arm, at(11, 0), conn=w.conn, cache_path=w.cache_path, evts=CALENDAR)
    assert out["reason"] == "entry_not_due" and out["words"] == "Its entry is not due now."
    assert len(out["rest"]) == len(arm["gates"]) + len((arm.get("skip_events") or {}).get("labels", []))


def test_without_a_spot_it_says_there_is_no_snapshot(tmp_path):
    w = world(tmp_path, keep=())
    out = builderform.today(
        w.config,
        w.arms["iron-fly-1000"],
        at(10, 0),
        conn=w.conn,
        cache_path=str(tmp_path / "missing.db"),
        evts=CALENDAR,
    )
    assert out["state"] == "no_snapshot" and out["reason"]


def test_each_trigger_form_the_schema_offers_is_one_core_accepts():
    from cherrypick.core import entrychecks as ec

    forms = builderform.schema()["trigger_forms"]
    ec.validate_trigger({k: {"at": "10:30", "within": 5}[k] for k in forms["at"]})
    sig = {
        "signal": {"kind": "gap", "direction": "up", "pct": 0.5},
        "window": {"open": "09:45", "close": "10:00"},
        "within": None,
        "daily": False,
        "developing": False,
    }
    ec.validate_trigger({k: sig[k] for k in forms["signal"]})


def test_the_command_opens_the_ledger_read_only_and_answers_on_stdout(tmp_path, monkeypatch, capsys):
    import io
    import json

    from cherrypick.automations import cli, db

    w = world(tmp_path, keep=())
    w.conn.close()
    opened = []
    monkeypatch.setattr(db, "connect", lambda *a, **k: pytest.fail("the ledger opened for writing"))
    real_ro = db.connect_ro

    def ro(path=None):
        opened.append(path)
        return real_ro(path)

    monkeypatch.setattr(db, "connect_ro", ro)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"name": "iron-fly-1000"})))
    assert cli.main(["--db", str(tmp_path / "paper.db"), "builder-today"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True and out["name"] == "iron-fly-1000" and opened == [str(tmp_path / "paper.db")]


def test_the_credit_trade_rules_are_the_engines_own_exits():
    s = builderform.schema()
    assert s["credit_rules"] == {"profit_target_pct": 50, "stop_credit_multiple": 1, "close_at_dte": 21}
    assert set(s["credit_rules"]) <= arms_mod.EXIT_KEYS
    assert "shapes" not in s, "the wizard is retired; strategies start an automation"


def test_why_there_was_nothing_to_read_is_said_in_words():
    assert builderform._unread({"refusal": "no_spot", "detail": "XYZ"}, "XYZ") == "no fresh XYZ price"
    held = builderform._unread({"refusal": "no_prev_close", "detail": "2030-01-02"}, "XYZ")
    assert held == "no XYZ close held for 2030-01-02"
    assert builderform._unread({"refusal": "some_other"}, "XYZ") == "some other"


def test_every_check_the_engine_can_stop_at_has_a_name():
    import re

    from cherrypick.automations import daywords, engine

    source = inspect.getsource(engine.decide)
    named = set(re.findall(r'(?:fail|ok)\("(\w+)"', source))
    assert {"entered_today", "group_max_open", "size"} <= named
    assert named - set(daywords.CHECKS) == set()
    arm = {"weekdays": [0], "limits": {"max_open": 2, "per_day": 1, "every_days": 14}}
    (gap,) = daywords.checks(arm, [("every_days", False, 3)])["checks"]
    assert (gap["label"], gap["read"], gap["needs"]) == ("Days since its last entry", "3", "14 or more")


def test_inside_its_window_a_quiet_signal_is_what_stops_it_not_the_clock():
    from types import SimpleNamespace

    from cherrypick.automations import daywords

    gap = {"kind": "gap", "direction": "up", "pct": 0.5}
    signal = {"kind": "trigger", "trigger": {"signal": gap, "window": {"open": "09:45", "close": "11:00"}}}
    orb = {"kind": "orb", "minutes": 60, "direction": "above", "latest": "13:00"}
    timed = {"kind": "trigger", "trigger": {"at": "10:30", "within": 5}}
    only = {"kind": "trigger", "trigger": {"at": "10:30", "within": 5, "only_when": [gap]}}

    def said(entry, value, minute):
        arm = {"name": "x", "weekdays": [0], "limits": {"max_open": 1, "per_day": 1}, "entry": entry}
        read = [("entry_not_due", False, value)]
        clock = f"{minute // 60:02d}:{minute % 60:02d}"
        (row,) = daywords.checks(arm, read, window="a–b", clock=clock)["checks"]
        d = SimpleNamespace(reason="entry_not_due", checks=read)
        return row["read"], builderform._why(arm, d, "INDX", minute)

    assert said(signal, "not_yet", 600) == ("10:00, not fired yet", "Its signal has not fired yet.")
    assert said(signal, "missed", 600)[0] == "10:00, fired earlier"
    assert said(signal, "not_yet", 560) == ("09:20", "Its entry is not due now.")
    # Data it could not read is not a signal that stayed quiet.
    assert said(signal, "stale_bars", 600) == (
        "10:00, could not be read",
        "The daily bars it reads were missing a session.",
    )
    assert said(signal, "no_developing_bar", 600)[1] == "What its signal reads was missing."
    assert said(orb, None, 660) == (
        "11:00, no breakout yet",
        "The price has not broken out of its opening range yet.",
    )
    assert said(orb, 650, 660)[0] == "11:00, broke out earlier"
    assert said(timed, 600, 600) == ("10:00", "Its entry is not due now.")
    assert said(only, "not_yet", 631)[0] == "10:31, not met"
