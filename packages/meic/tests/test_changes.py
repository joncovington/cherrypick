"""MEIC's changes tab: whom an arm is read against, which rule changes restart its count, and that the
figures are core's own pairing. Invented ledgers and registries only."""

import json
import sqlite3
from datetime import date, timedelta

import pytest
from cherrypick.core import changes as core_changes
from cherrypick.core import compare

from cherrypick.meic import changes, cli

START = date(2026, 10, 5)
DAYS = [d.isoformat() for i in range(60) if (d := START + timedelta(days=i)).weekday() < 5]
TODAY = "2026-12-31"

HOLDS = {
    "per_side_stop_management": False,
    "symbols": ["SPX"],
    "stop_trigger_ratio": 0.95,
    "stop_type": "spread",
}
STOPS = {**HOLDS, "per_side_stop_management": True, "stop_trigger_ratio": 2.0, "stop_resting": True}
PROFILES = {
    "control": {"_summary": "samples everything"},
    "capped": {"_summary": "capped", "max_open_bp_dollars": 5000},
    "one": {},
    "three": {"_against": "one"},
    "later": {"_against": "one", "_since": "2027-01-04"},
    "gone": {"_summary": "Retired: one with a floor", "_against": "one", "enabled": False},
}
RESOLVED = {
    "control": HOLDS,
    "capped": {**HOLDS, "max_open_bp_dollars": 5000},
    "one": {**STOPS, "daily_ic_trade_target": 1},
    "three": {**STOPS, "daily_ic_trade_target": 3},
    "later": STOPS,
    "gone": STOPS,
}
NAMES = ["control", "capped", "one", "three", "later"]


def _rows(arm, days, net, n=1):
    return [
        {"arm": arm, "session": d, "net_pnl": net + i % 3, "capital": 900.0, "symbol": "SPX"}
        for i, d in enumerate(days)
        for _ in range(n)
    ]


def _brk(day, kind, scope="*"):
    return {"break_date": day, "scope": scope, "kind": kind, "reason": f"{kind} said why"}


LEDGER = (
    _rows("control", DAYS, 10.0, n=4)
    + _rows("capped", DAYS, 30.0)
    + _rows("one", DAYS[5:], 12.0)
    + _rows("three", DAYS[5:], 2.0, n=3)
    + _rows("gone", DAYS[5:20], 12.0)
    + _rows("advised:late", DAYS[:12], 1.0)
)


def _doc(breaks=(), scope="since", **kw):
    args = {"records": LEDGER, "profiles": PROFILES, "resolved": RESOLVED, "names": NAMES, "session": TODAY}
    args.update(kw)
    return changes.document(
        args.pop("records"),
        breaks,
        args.pop("profiles"),
        args.pop("resolved"),
        args.pop("names"),
        scope=scope,
        **args,
    )


def _by(doc, key="changes"):
    return {c["arm"]: c for c in doc[key]}


def test_an_arm_is_read_against_the_one_its_registry_entry_names_else_control():
    got = _by(_doc())
    assert {a: c["against"] for a, c in got.items()} == {
        "capped": "control",
        "one": "control",
        "three": "one",
        "later": "one",
    }
    assert _by(_doc(), "past")["gone"]["against"] == "one"


@pytest.mark.parametrize("asked", ["nobody", "three", "_note"])
def test_a_name_that_is_no_other_arm_falls_back_to_control_and_says_so(asked):
    profiles = {**PROFILES, "three": {"_against": asked}, "_note": {}}
    assert changes.against_of("three", profiles) == ("control", asked)


def test_an_arm_trading_now_is_read_only_against_another_trading_now():
    profiles = {**PROFILES, "three": {"_against": "gone"}}
    c = _by(_doc(profiles=profiles))["three"]
    assert (c["against"], c["asked"]) == ("control", "gone")
    # One that ended may still name another that did.
    past = {**PROFILES, "gone": {"_against": "ended"}, "ended": {"enabled": False}}
    assert _by(_doc(profiles=past), "past")["gone"]["against"] == "ended"


def test_a_stop_setting_left_out_is_on_as_the_loop_reads_it():
    bare = {k: v for k, v in STOPS.items() if k != "per_side_stop_management"}
    resolved = {**RESOLVED, "one": bare}
    doc = _doc([_brk(DAYS[20], "stop_rule_changed")], resolved=resolved)
    assert _by(doc)["one"]["since"] == DAYS[20]
    assert {"label": "Stop at, of the credit", "against": "no stop", "own": "2×"} in _by(doc)["one"][
        "settings"
    ]


def test_stops_switched_on_or_off_for_the_whole_book_restarts_every_arm():
    assert _by(_doc([_brk(DAYS[20], "stop_changed")]))["capped"]["since"] == DAYS[20]


def test_two_changes_of_one_kind_on_one_day_keep_their_own_reasons():
    breaks = [
        {**_brk(DAYS[20], "config_changed", "one"), "reason": "wider"},
        {**_brk(DAYS[20], "config_changed", "capped"), "reason": "bigger"},
        {**_brk(DAYS[20], "config_changed", "three"), "reason": "wider"},
    ]
    got = {r["reason"]: r["arms"] for r in _doc(breaks)["rules"]}
    assert got == {"wider": ["one", "three"], "bigger": ["capped"]}


def test_a_condor_with_no_net_is_counted_once_however_many_pairs_it_sits_in():
    broken = [{**_rows("control", DAYS[30:31], 0.0)[0], "net_pnl": None}]
    doc = _doc(records=LEDGER + broken)
    assert (_by(doc)["capped"]["unscored"], _by(doc)["one"]["unscored"]) == (1, 1)
    assert doc["unscored"] == {"changes": 1, "past": 0}
    early = [{**broken[0], "session": DAYS[6]}]
    assert _doc(records=LEDGER + early)["unscored"] == {"changes": 1, "past": 1}


def test_a_stop_change_restarts_only_arms_that_stop_and_whoever_is_read_against_them():
    got = _by(_doc([_brk(DAYS[20], "stop_rule_changed")]))
    assert got["capped"]["since"] == DAYS[0]
    assert (got["one"]["since"], got["three"]["since"]) == (DAYS[20], DAYS[20])
    assert got["capped"]["sessions"] == len(DAYS)
    assert got["one"]["sessions"] == len(DAYS) - 20


def test_a_pair_restarts_when_only_the_arm_it_is_read_against_was_touched():
    got = _by(_doc([_brk(DAYS[15], "config_changed", "control"), _brk(DAYS[18], "gate_changed", "one")]))
    assert got["capped"]["since"] == DAYS[15]
    assert got["three"]["since"] == DAYS[18]


def test_an_unknown_book_wide_change_restarts_every_arm():
    got = _by(_doc([_brk(DAYS[12], "something_new")]))
    assert {c["since"] for c in got.values() if c["since"]} == {DAYS[12]}


@pytest.mark.parametrize("kind", ["partial_session", "gex_surface", "arm_retired"])
def test_what_is_no_rule_change_restarts_nothing_and_is_not_listed(kind):
    doc = _doc([_brk(DAYS[12], kind), _brk(DAYS[12], kind, "capped")])
    assert _by(doc)["capped"]["since"] == DAYS[0]
    assert doc["rules"] == []


def test_a_change_before_an_arm_began_or_after_today_binds_nothing():
    doc = _doc([_brk(DAYS[3], "something_new"), _brk("2027-02-01", "something_new")])
    assert _by(doc)["three"]["since"] == DAYS[5]
    assert [(r["date"], r["arms"]) for r in doc["rules"]] == [(DAYS[3], ["control", "capped"])]


def test_a_count_starts_at_the_first_session_both_arms_had_and_ends_today():
    got = _by(_doc())
    assert got["one"]["since"] == DAYS[5]
    late = _rows("capped", ["2027-01-05"], 500.0) + _rows("control", ["2027-01-05"], 0.0)
    doc = _doc(records=LEDGER + late)
    assert (_by(doc)["capped"]["sessions"], _by(doc)["capped"]["last"]) == (len(DAYS), DAYS[-1])
    assert (doc["first"], doc["last"]) == (DAYS[0], DAYS[-1])


def test_an_arm_that_ended_carries_no_chart_and_one_running_carries_what_it_sets():
    doc = _doc()
    assert all(c["path"] == [] and c["settings"] == [] for c in doc["past"])
    assert _by(doc)["three"]["settings"] == [{"label": "Condors a day, target", "against": "1", "own": "3"}]


def test_an_arm_with_no_session_is_listed_after_every_one_that_has_some():
    # `aaa` would come first by name, and no count of sessions would decide either.
    names, few = (
        [*NAMES, "aaa"],
        _rows("control", DAYS[:4], 0.0) + _rows("three", DAYS[:4], 0.0) + _rows("one", DAYS[:4], 0.0),
    )
    order = [c["arm"] for c in _doc(records=few, names=names)["changes"]]
    assert order.index("three") < order.index("aaa")


def test_an_arm_that_ended_is_read_over_its_own_life():
    breaks = [_brk(DAYS[8], "something_new"), _brk(DAYS[30], "something_new")]
    past = _by(_doc(breaks), "past")
    assert (past["gone"]["since"], past["gone"]["sessions"]) == (DAYS[8], 12)
    assert past["gone"]["says"] == "one with a floor"
    # A study has no settings to look up, so a stop change is taken to have touched it.
    assert _by(_doc([_brk(DAYS[4], "stop_rule_changed")]), "past")["advised:late"]["since"] == DAYS[4]
    assert {a: c["state"] for a, c in past.items()} == {"gone": "retired", "advised:late": "study"}


def test_the_whole_era_restarts_nothing_and_still_lists_the_changes():
    doc = _doc([_brk(DAYS[20], "something_new")], scope="all")
    assert _by(doc)["capped"]["sessions"] == len(DAYS)
    assert doc["rules"][0]["sessions"] == len(DAYS) - 20
    with pytest.raises(ValueError):
        _doc(scope="else")


def test_every_arm_trading_now_is_listed_whether_or_not_it_has_a_session():
    doc = _doc([_brk("2026-12-20", "stop_rule_changed")])
    got = _by(doc)
    assert set(got) == {"capped", "one", "three", "later"}
    assert (got["one"]["sessions"], got["one"]["gap"], got["one"]["reading"]) == (0, None, "too_early")
    assert (got["later"]["state"], got["later"]["starts"]) == ("later", "2027-01-04")
    assert [c["arm"] for c in doc["changes"]][0] == "capped"
    assert [c["arm"] for c in doc["changes"]][-1] == "later"


def test_the_figures_are_cores_own_pairing_and_reading():
    c = _by(_doc())["capped"]
    vs = compare.pair_with_control(
        [r for r in LEDGER if r["arm"] == "capped"],
        [r for r in LEDGER if r["arm"] == "control"],
        schema="meic_ic",
    )
    read = core_changes.reading(vs)
    assert (c["gap"], c["range"], c["sessions"]) == tuple(
        vs["per_entry"][k] for k in ("mean_diff", "ci", "sessions")
    )
    assert (c["reading"], c["togo"], c["direction"]) == (
        read["reading"],
        read["sessions_to_decision"],
        "better",
    )
    # The chart's last point is the card's own figures.
    assert c["path"][-1] == [c["paired_last"], c["gap"], *c["range"]]
    assert len(c["path"]) == c["sessions"] - changes.PATH_FROM + 1


def test_the_gap_without_its_ends_and_a_condor_with_no_net():
    days = DAYS[:4]
    rows = [
        {"arm": a, "session": d, "net_pnl": v}
        for a, vs in (("x", [100, 1, 3, -500]), ("y", [0, 0, 0, 0]))
        for d, v in zip(days, vs, strict=True)
    ]
    mine, theirs = rows[:4], rows[4:]
    assert changes.pair(mine, theirs, path=False)["trimmed"] == 2.0
    assert changes.pair(mine[:2], theirs[:2], path=False)["trimmed"] is None
    assert changes.pair([*mine, {**mine[0], "net_pnl": None}], theirs, path=False)["unscored"] == 1


def test_settings_say_what_differs_and_no_stop_detail_beside_an_arm_with_no_stop():
    def said(a, b):
        return [
            (s["label"], s["against"], s["own"]) for s in changes.settings_between(a, b, RESOLVED, PROFILES)
        ]

    assert said("capped", "control") == [("Most buying power open", "no limit", "$5000")]
    assert said("three", "one") == [("Condors a day, target", "1", "3")]
    assert ("Stop at, of the credit", "no stop", "2×") in said("one", "control")
    assert not {"Stop on", "Stop each side", "Resting stop"} & {x[0] for x in said("one", "control")}
    assert said("capped", "nobody") == []
    sampler = {**RESOLVED, "control": {**HOLDS, "daily_ic_trade_target": 999}}
    got = changes.settings_between("one", "control", sampler, PROFILES)
    assert {"label": "Condors a day, target", "against": "no limit", "own": "1"} in got


def test_a_per_symbol_map_is_cut_to_what_the_arm_trades():
    resolved = {
        "a": {"symbols": ["SPX"], "wing_widths_by_symbol": {"SPX": [10], "XSP": [1]}},
        "b": {"symbols": ["SPX"], "wing_widths_by_symbol": {"SPX": [10], "XSP": [2]}},
    }
    assert changes.settings_between("a", "b", resolved, {}) == []


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    path = tmp_path / "paper.db"
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE ic_trades (ic_order_id TEXT, symbol TEXT, arm TEXT, pnl REAL, fees REAL, exit_time TEXT,"
        " trade_date TEXT, era TEXT)"
    )
    db.execute("CREATE TABLE measurement_breaks (break_date TEXT, scope TEXT, kind TEXT, reason TEXT)")
    i = 0
    for d in DAYS[:12]:
        for arm, symbol, era in (
            ("control", "SPX", "now"),
            ("capped", "SPX", "now"),
            ("capped", "XSP", "now"),
            ("control", "XSP", "old"),
            ("capped", "XSP", "old"),
        ):
            i += 1
            db.execute(
                "INSERT INTO ic_trades VALUES (?,?,?,?,?,?,?,?)",
                (str(i), symbol, arm, 5.0, 1.0, f"{d}T16:00", d, era),
            )
    db.commit()
    db.close()
    monkeypatch.setattr("cherrypick.meic.paper.load_profiles", lambda: PROFILES)
    monkeypatch.setattr("cherrypick.meic.paper.load_base_config", lambda: dict(HOLDS))
    return path


@pytest.mark.parametrize(
    "kw, want",
    [
        ({"era": "now", "symbol": "SPX"}, 12),
        ({"era": "now", "symbol": "XSP"}, 0),
        ({"era": "old", "symbol": "XSP"}, 12),
        ({"era": "old", "symbol": "SPX"}, 0),
    ],
)
def test_the_read_obeys_its_symbol_and_its_era(ledger, kw, want):
    doc = changes.read(db_path=ledger, session=TODAY, **kw)
    assert _by(doc)["capped"]["sessions"] == want


def test_the_command_prints_the_read_and_says_why_it_could_not(ledger, capsys, monkeypatch):
    assert cli.main(["--db", str(ledger), "changes", "--session", TODAY, "--scope", "all"]) == 0
    assert json.loads(capsys.readouterr().out)["scope"] == "all"
    monkeypatch.setattr("cherrypick.meic.paper.load_base_config", lambda: 1 / 0)
    assert cli.main(["--db", str(ledger), "changes"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and "ZeroDivisionError" in out["error"]


def test_no_ledger_yet_still_lists_the_arms(tmp_path, ledger):
    doc = changes.read(db_path=tmp_path / "none.db", session=TODAY)
    assert {c["arm"] for c in doc["changes"]} == {"capped", "one", "three", "later"}
