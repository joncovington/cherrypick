"""MEIC's help tab: what each arm sets, which settings differ from the arm it is read against, its question
out of `_asks`, and why the ones that stopped did. Invented ledgers and registries only."""

import json
import sqlite3

import pytest

from cherrypick.meic import changes, cli, guide, paper

TODAY = "2026-12-01"
BASE = {
    "symbols": ["SPX"],
    "entry_window_start": "10:00",
    "entry_window_end": "14:30",
    "per_side_stop_management": False,
    "stop_trigger_ratio": 0.95,
    "wing_width_points": 10,
}
PROFILES = {
    "zebra": {"_against": "one"},
    "control": {"_summary": "samples everything"},
    "capped": {
        "_summary": "capped",
        "_asks": "Does a cap cost anything? It waits. Is that slower?",
        "_note": "the long note",
    },
    "one": {"_asks": "No question mark here"},
    "lost": {"_against": "nobody", "_since": "2026-12-02"},
    "quit": {
        "_summary": "Retired: a floor",
        "_retired": "2026-11-26",
        "_retired_note": "it cost money",
        "_disabled_note": "not this",
    },
    "paused": {"_disabled_note": "switched off for now"},
    "silent": {},
    "never": {},
    "live-one": {"_disabled_note": "live only"},
    "_comment": {},
}
RESOLVED = {
    "control": BASE,
    "capped": {**BASE, "max_open_bp_dollars": 5000},
    "one": {
        **BASE,
        "per_side_stop_management": True,
        "stop_trigger_ratio": 2.0,
        "daily_ic_trade_target": 1,
        "paper_entry_window_start": "14:00",
        "min_credit_pct_of_width": 0.2,
    },
    "zebra": {**BASE, "daily_ic_trade_target": 3, "short_delta_target": 0.12},
    "lost": BASE,
}
NAMES = ["zebra", "one", "control", "capped", "lost"]
LIVES = {
    "control": ("2026-10-01", "2026-11-30"),
    "capped": ("2026-10-05", "2026-11-30"),
    "quit": ("2026-10-01", "2026-11-19"),
    "paused": ("2026-10-01", "2026-11-25"),
    "silent": ("2026-10-01", "2026-11-27"),
    "advised:x": ("2026-10-01", "2026-10-20"),
}


def _doc(**kw):
    return guide.document(
        kw.get("lives", LIVES),
        PROFILES,
        RESOLVED,
        NAMES,
        session=kw.get("session", TODAY),
        live_arm="live-one",
    )


def _arm(name, **kw):
    return next(a for a in _doc(**kw)["arms"] if a["arm"] == name)


def test_cells_say_each_setting_plainly():
    assert guide.cells(RESOLVED["one"]) == {
        "when": ["14:00", "14:30"],
        "a_day": "1",
        "delta": "by VIX",
        "wings": "10",
        "stop": "2× credit",
        "buying_power": "no limit",
    }
    assert guide.cells(RESOLVED["control"])["stop"] == "none"
    assert guide.cells(RESOLVED["capped"])["buying_power"] == "$5,000"
    assert guide.cells(RESOLVED["zebra"])["delta"] == "12"
    assert guide.cells({**BASE, "daily_ic_trade_target": changes.NO_COUNT_CAP})["a_day"] == "no limit"
    assert guide.cells({"per_side_stop_management": True})["stop"] is None


@pytest.mark.parametrize(
    ("params", "said"),
    [
        ({"symbols": ["SPX"], "wing_width_points": 25, "wing_widths_by_symbol": {"SPX": [5]}}, "25"),
        ({"symbols": ["SPX"], "wing_widths_by_symbol": {"SPX": [5, 10]}}, "5 or 10"),
        (
            {"symbols": ["SPX", "XSP"], "wing_widths_by_symbol": {"SPX": [10], "DEFAULT": [1]}},
            "SPX 10, XSP 1",
        ),
        ({"symbols": ["SPX", "NDX"], "wing_widths_by_symbol": {"DEFAULT": [10]}}, "10"),
        ({"symbols": ["SPX"]}, None),
    ],
)
def test_wings_are_the_widths_an_arm_may_buy(params, said):
    assert guide._wings(params) == said


def test_every_setting_that_differs_is_in_a_column_or_counted_in_also():
    one = _arm("one")
    assert one["against"] == "control"
    assert one["differs"] == ["when", "a_day", "stop"]
    keys = {r["key"] for r in changes.unlike("one", "control", RESOLVED, PROFILES)}
    in_columns = {k for c in one["differs"] for k in guide.COLUMNS[c] & keys}
    assert one["also"] == len(keys - in_columns) > 0
    assert len(one["settings"]) == len(changes.settings_between("one", "control", RESOLVED, PROFILES))
    assert all(set(row) == {"label", "against", "own"} for row in one["settings"])


def test_an_arm_is_read_against_the_one_the_changes_tab_names():
    assert (_arm("control")["against"], _arm("control")["settings"]) == (None, [])
    assert _arm("zebra")["against"] == "one"
    lost = _arm("lost")
    assert (lost["against"], lost["asked"], lost["settings"], lost["also"]) == ("control", "nobody", [], 0)


def test_the_question_ends_at_its_first_mark_and_the_rest_says_how():
    capped = _arm("capped")
    assert (capped["asks"], capped["how"]) == ("Does a cap cost anything?", "It waits. Is that slower?")
    assert (capped["says"], capped["note"]) == ("capped", "the long note")
    assert (_arm("one")["asks"], _arm("one")["how"]) == ("No question mark here", None)
    assert (_arm("control")["asks"], _arm("control")["says"]) == (None, "samples everything")


def test_an_arm_has_started_once_it_traded_or_its_day_came():
    assert (_arm("lost")["started"], _arm("lost")["starts"]) == (False, "2026-12-02")
    assert _arm("lost", session="2026-12-02")["started"]
    assert _arm("lost", lives={"lost": ("2026-11-30", "2026-11-30")})["started"]
    assert _arm("zebra")["started"]
    assert _arm("zebra")["first"] is None


def test_control_is_first_and_the_rest_keep_the_registrys_order():
    assert [a["arm"] for a in _doc()["arms"]] == ["control", "zebra", "one", "capped", "lost"]


def test_past_arms_lead_with_lives_then_the_those_that_say_why():
    past = _doc()["past"]
    assert [(p["arm"], p["state"]) for p in past] == [
        ("live-one", "live"),
        ("quit", "ended"),
        ("paused", "ended"),
        ("silent", "ended"),
        ("advised:x", "gone"),
        ("never", "off"),
    ]
    by = {p["arm"]: p for p in past}
    assert (by["quit"]["says"], by["quit"]["why"], by["quit"]["last"]) == (
        "a floor",
        "it cost money",
        "2026-11-19",
    )
    assert by["paused"]["why"] == "switched off for now"
    assert (by["advised:x"]["why"], by["advised:x"]["first"]) == (None, "2026-10-01")


@pytest.mark.parametrize("column", ["arm", "risk_profile"])
def test_lives_are_an_arms_first_and_last_session_under_either_column(tmp_path, column):
    db = tmp_path / "paper.db"
    with sqlite3.connect(db) as c:
        c.execute(f"CREATE TABLE ic_trades (trade_date TEXT, {column} TEXT, status TEXT)")
        c.executemany(
            "INSERT INTO ic_trades VALUES (?, ?, ?)",
            [
                ("2026-10-30", "a", "cancelled"),
                ("2026-11-03", "a", None),
                ("2026-11-01", "a", "expired"),
                ("2026-11-02", "b", "stopped"),
                ("2026-11-02", None, "expired"),
            ],
        )
    c.close()
    assert guide._lives(db) == {"a": ("2026-11-01", "2026-11-03"), "b": ("2026-11-02", "2026-11-02")}


def test_the_base_config_reads_a_note_in_utf8_whatever_the_machines_default(tmp_path, monkeypatch):
    path = tmp_path / "meic.json"
    path.write_bytes('{"_note": "10 \u2014 20"}'.encode())
    monkeypatch.setenv("MEIC_CONFIG", str(path))
    assert paper.load_base_config() == {"_note": "10 \u2014 20"}


def test_no_ledger_is_no_sessions(tmp_path):
    assert guide._lives(tmp_path / "none.db") == {}
    sqlite3.connect(tmp_path / "bare.db").close()
    assert guide._lives(tmp_path / "bare.db") == {}


def test_the_verb_prints_the_read_and_fails_plainly(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(paper, "load_profiles", lambda *a, **k: {"control": {"enabled": True, "_note": "n"}})
    monkeypatch.setattr(paper, "load_base_config", lambda *a, **k: dict(BASE))
    argv = ["--db", str(tmp_path / "none.db"), "arm-guide", "--session", TODAY]
    assert cli.main(argv) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["ok"], out["session"], [a["arm"] for a in out["arms"]], out["past"]) == (
        True,
        TODAY,
        ["control"],
        [],
    )

    def broken(*a, **k):
        raise KeyError("x")

    monkeypatch.setattr(paper, "load_profiles", broken)
    assert cli.main(argv) == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False
