"""core.portfolio: how a set of arms behaves held together (packages/core/docs/module-map.md).

The guards, each broken on purpose while this was written: a period before an arm's first close is
not zero-filled; equal-risk weighting leaves correlations unchanged and equalises the arms' spread;
and the two correlation definitions are kept apart.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from cherrypick.core import portfolio as P
from cherrypick.core.portfolio import __main__ as cli

# Ten consecutive NYSE sessions (2026-09-14 .. 09-25; no holidays).
DAYS = [f"2026-09-{d:02d}" for d in (14, 15, 16, 17, 18, 21, 22, 23, 24, 25)]
START, END = DAYS[0], DAYS[-1]


def _series(values, days=DAYS):
    return {d: v for d, v in zip(days, values, strict=True) if v is not None}


def test_pearson_refuses_what_it_cannot_measure():
    assert P.pearson([1, 2], [2, 4]) is None  # under three points
    assert P.pearson([1, 1, 1], [1, 2, 3]) is None  # no variance
    assert P.pearson([1, 2, 3], [2, 4, 6]) == 1.0


def test_zero_filled_and_similarity_answer_different_questions():
    # b trades only on a's good days, and moves against a then: on shared days they disagree, but
    # over every day b's zeros line up with a's bad ones.
    a = _series([10, -10, 10, -10, 10, -10, 10, -10, 12, -9])
    b = _series([1, None, 3, None, 2, None, 4, None, 1, None])
    out = P.portfolio({"a": a, "b": b}, start=START, end=END)
    [pair] = out["correlation"]
    assert pair["zero_filled"] > 0.5
    assert pair["similarity"] < 0
    assert (pair["zero_filled_periods"], pair["similarity_periods"]) == (10, 5)


def test_an_arm_contributes_nothing_before_its_first_close():
    a = _series([5, -3, 2, 4, -1, 3, -2, 1, 2, -1])
    late = _series([None, None, None, None, None, 2, -1, 3, -2, 1])
    out = P.portfolio({"a": a, "late": late}, start=START, end=END, weights="booked", min_periods=3)
    [pair] = out["correlation"]
    assert pair["zero_filled_periods"] == 5  # not ten: before 09-21 "late" did not exist
    assert out["shared"] == {
        "from": "2026-09-21",
        "periods": 5,
        "thin": False,
        "arms": ["a", "late"],
        "too_new": [],
    }
    assert [c["net"] for c in out["contribution"]] == [10.0, 3.0]


def test_an_arm_too_new_to_count_does_not_empty_everyone_else_s_window():
    a = _series([5, -8, 2, 4, -6, 3, -2, 1, 2, -1])
    b = _series([1, 2, -3, 1, -1, 2, 2, -2, 1, 1])
    newcomer = _series([None] * 9 + [4])
    out = P.portfolio({"a": a, "b": b, "new": newcomer}, start=START, end=END, min_periods=5)
    assert out["shared"]["periods"] == 10 and out["shared"]["too_new"] == ["new"]
    assert out["effective_arms"] is not None


def test_identical_arms_are_one_bet_and_offsetting_arms_cancel_their_drawdown():
    a = _series([5, -8, 2, 4, -6, 3, -2, 1, 2, -1])
    same = P.portfolio({"a": a, "b": dict(a)}, start=START, end=END, min_periods=3)
    assert same["effective_arms"] == 1.0
    assert same["drawdown"]["benefit"] == 0.0
    mirror = {d: -v for d, v in a.items()}
    hedged = P.portfolio({"a": a, "b": mirror}, start=START, end=END)
    assert hedged["drawdown"]["combined"] == 0.0 and hedged["drawdown"]["benefit"] == 1.0


def test_two_uncorrelated_equal_arms_count_as_two():
    a = _series([1, -1, 1, -1, 1, -1, 1, -1, 1, -1])
    b = _series([1, 1, -1, -1, 1, 1, -1, -1, 1, 1])  # covariance with a exactly 0
    out = P.portfolio({"a": a, "b": b}, start=START, end=END, min_periods=3)
    assert out["correlation"][0]["zero_filled"] == 0.0
    assert 1.95 <= out["effective_arms"] <= 2.0


def test_equal_risk_scales_a_large_book_down_and_leaves_correlation_alone():
    a = _series([5, -8, 2, 4, -6, 3, -2, 1, 2, -1])
    c = _series([1, 2, -3, 1, -1, 2, 2, -2, 1, 1])
    big = {d: v * 100 for d, v in c.items()}
    booked = P.portfolio({"a": a, "big": big}, start=START, end=END, weights="booked")
    equal = P.portfolio({"a": a, "big": big}, start=START, end=END, weights="equal_risk")
    assert booked["correlation"][0]["zero_filled"] == equal["correlation"][0]["zero_filled"]
    scaled = {x["key"]: x["sd"] * x["scale"] for x in equal["arms"]}
    assert scaled["a"] == pytest.approx(scaled["big"], rel=1e-3)
    assert abs(booked["contribution"][1]["share"]) > 0.9  # booked, the big book is the portfolio


def test_worst_periods_say_how_many_arms_lost():
    a = _series([5, -8, 2, 4, -6, 3, -2, 1, 2, -1])
    b = _series([1, -2, 1, -1, 3, 1, None, 1, -1, 1])
    out = P.portfolio({"a": a, "b": b}, start=START, end=END, weights="booked")
    worst = out["worst_periods"][0]
    assert (worst["period"], worst["net"], worst["arms_lost"], worst["arms_traded"]) == (
        "2026-09-15",
        -10.0,
        2,
        2,
    )


def test_weeks_sum_each_arm_by_iso_week():
    a = _series([1, 1, 1, 1, 1, 2, 2, 2, 2, 2])
    out = P.portfolio({"a": a}, start=START, end=END, period="week", weights="booked")
    assert out["window"]["combined_periods"] == 2
    assert out["arms"][0]["periods_traded"] == 2 and out["arms"][0]["net"] == 15.0


def test_an_arm_with_no_closes_is_named_not_zero_filled():
    a = _series([5, -8, 2, 4, -6, 3, -2, 1, 2, -1])
    out = P.portfolio({"a": a, "idle": {}}, start=START, end=END)
    assert out["no_closes"] == ["idle"] and out["correlation"] == []


def test_the_cli_reads_each_arm_as_the_metrics_cli_does(tmp_path, capsys):
    path = tmp_path / "meic.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (symbol TEXT, risk_profile TEXT, pnl REAL, fees REAL, exit_time TEXT, "
        "experiment_id TEXT)"
    )
    conn.executemany(
        "INSERT INTO ic_trades VALUES ('SPX', ?, ?, 1.0, ?, ?)",
        [
            ("control", 10.0, "2026-09-14T15:45:00", None),
            ("control", 20.0, "2026-09-14T15:50:00", None),
            ("control", -5.0, "2026-09-15T15:45:00", None),
            ("advised:control", 99.0, "2026-09-14T15:45:00", "exp-1"),  # another group: not mixed in
        ],
    )
    conn.commit()
    conn.close()
    manifest = [{"key": "meic:control", "db": str(path), "schema": "meic_ic", "tag": "control", "era": None}]
    cli.main(
        ["read", "--manifest", json.dumps(manifest), "--start", START, "--end", END, "--weights", "booked"]
    )
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] and doc["failures"] == []
    assert doc["arms"][0]["net"] == 22.0  # (10-1) + (20-1) + (-5-1)


def test_a_live_arm_reads_the_closes_it_took_not_the_account(tmp_path, capsys):
    """A live MEIC close's `arm` is the account ('live'); the console asks for the arm that took it,
    as `core.metrics` groups it, so the read matches on `live_arm`."""
    path = tmp_path / "meic_trades.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (symbol TEXT, arm TEXT, live_arm TEXT, pnl REAL, fees REAL, exit_time TEXT)"
    )
    conn.executemany(
        "INSERT INTO ic_trades VALUES ('SPX', 'live', ?, ?, 1.0, ?)",
        [
            ("pm-200", 10.0, "2026-09-14T15:45:00"),
            ("pm-200", -5.0, "2026-09-15T15:45:00"),
            (None, 99.0, "2026-09-14T15:45:00"),
        ],
    )
    conn.commit()
    conn.close()
    # An era on a schema whose records carry none is ignored, as it always was, not refused.
    manifest = [
        {"key": f"meic:{tag}", "db": str(path), "schema": "meic_ic", "tag": tag, "era": era}
        for tag, era in (("pm-200", "stray"), ("live", None))
    ]
    cli.main(
        ["read", "--manifest", json.dumps(manifest), "--start", START, "--end", END, "--weights", "booked"]
    )
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] and doc["failures"] == []
    nets = {a["key"]: a["net"] for a in doc["arms"]}
    # (10-1) + (-5-1); the close with no arm recorded stays under the account.
    assert nets == {"meic:pm-200": 3.0, "meic:live": 98.0}


def test_an_unreadable_arm_is_named_not_read_as_zeros(capsys, tmp_path):
    manifest = [
        {
            "key": "x",
            "db": str(tmp_path / "missing" / "nope.db"),
            "schema": "meic_ic",
            "tag": "c",
            "era": None,
        }
    ]
    cli.main(["read", "--manifest", json.dumps(manifest), "--start", START, "--end", END])
    doc = json.loads(capsys.readouterr().out)
    assert [f["key"] for f in doc["failures"]] == ["x"] and doc["arms"] == []


# --- chosen windows (#997 item 6) -------------------------------------------------------------------


def test_the_window_resolves_from_the_floor_shared_and_last():
    series = {"a": _series([1] * 10), "b": _series([None] * 4 + [1] * 6)}
    assert P.resolve_window(series, floor=START) == (START, END)
    assert P.resolve_window(series, floor=START, start="shared") == (DAYS[4], END)  # b's first close
    assert P.resolve_window(series, floor=START, last=3) == (DAYS[7], END)
    assert P.resolve_window(series, floor=DAYS[2], start=START) == (DAYS[2], END)  # never before the floor
    # A backtest arm counts from its run's start, not its first close.
    assert P.resolve_window(series, floor=START, start="shared", span_from={"b": DAYS[1]}) == (DAYS[1], END)


def test_halves_split_the_periods_and_before_is_as_many_again_cut_at_the_floor():
    halves = P.compare_windows(DAYS[0], DAYS[9], floor=START, how="halves")
    assert [(w["start"], w["end"]) for w in halves] == [(DAYS[0], DAYS[4]), (DAYS[5], DAYS[9])]
    assert P.compare_windows(DAYS[6], DAYS[9], floor=START, how="before") == [
        {"kind": "before", "start": DAYS[2], "end": "2026-09-21"}
    ]
    assert P.compare_windows(DAYS[6], DAYS[9], floor=DAYS[4], how="before")[0]["start"] == DAYS[4]
    assert P.compare_windows(START, END, floor=START, how="before") == [
        {"kind": "before", "start": None, "end": None}
    ]


def _ledger(tmp_path, rows):
    path = tmp_path / "meic.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ic_trades (symbol TEXT, risk_profile TEXT, pnl REAL, fees REAL, exit_time TEXT, "
        "experiment_id TEXT, entry_time TEXT, wing_width REAL, net_credit REAL, quantity INTEGER)"
    )
    conn.executemany(
        "INSERT INTO ic_trades VALUES ('SPX', ?, ?, 0, ?, NULL, ?, 10, 1, 1)",
        [(arm, pnl, f"{day}T15:45:00", f"{day}T10:00:00") for arm, day, pnl in rows],
    )
    conn.commit()
    conn.close()
    return str(path)


def _manifest(db, *tags):
    return json.dumps([{"key": t, "db": db, "schema": "meic_ic", "tag": t, "era": None} for t in tags])


def test_an_arm_that_closed_before_a_chosen_window_spans_it_from_its_start(tmp_path, capsys):
    # `a` closed before the window and again on its last day: it was running all along, so the
    # window's quiet days are its zeros, not days before it existed.
    db = _ledger(
        tmp_path, [("a", DAYS[1], 5.0), ("a", DAYS[9], -3.0), ("b", DAYS[5], 2.0), ("b", DAYS[9], 1.0)]
    )
    cli.main(
        [
            "read",
            "--manifest",
            _manifest(db, "a", "b"),
            "--start",
            START,
            "--from",
            DAYS[4],
            "--weights",
            "booked",
        ]
    )
    doc = json.loads(capsys.readouterr().out)
    assert (doc["window"]["start"], doc["window"]["end"], doc["floor"]) == (DAYS[4], END, START)
    arms = {a["key"]: a for a in doc["arms"]}
    assert arms["a"]["periods_in_span"] == 6 and arms["a"]["net"] == -3.0  # its pre-window close left out
    assert arms["b"]["periods_in_span"] == 5  # b's first close is in the window: it counts from there
    # Risk held at once reads the window's trades only.
    assert doc["open_risk"]["sessions"] == 2  # DAYS[5] and DAYS[9]; DAYS[1] is before it


def test_compare_reads_the_same_arms_again_over_each_window(tmp_path, capsys):
    db = _ledger(tmp_path, [("a", d, float(i % 3 - 1)) for i, d in enumerate(DAYS)] + [("b", DAYS[7], 4.0)])
    cli.main(["read", "--manifest", _manifest(db, "a", "b"), "--start", START, "--compare", "halves"])
    doc = json.loads(capsys.readouterr().out)
    rows = doc["compare"]["windows"]
    assert doc["compare"]["how"] == "halves"
    assert [(r["kind"], r["start"], r["end"], r["periods"]) for r in rows] == [
        ("window", START, END, 10),
        ("first_half", START, DAYS[4], 5),
        ("second_half", DAYS[5], END, 5),
    ]
    assert rows[1]["no_closes"] == ["b"] and rows[2]["no_closes"] == []
    assert rows[0]["combined_net"] == doc["combined_net"]
    cli.main(["read", "--manifest", _manifest(db, "a"), "--start", START, "--compare", "before"])
    assert json.loads(capsys.readouterr().out)["compare"]["windows"][1] == {
        "kind": "before",
        "start": None,
        "end": None,
    }


def test_a_window_s_highest_correlation_is_never_a_thin_pair():
    a = _series([5, -8, 2, 4, -6, 3, -2, 1, 2, -1])
    b = _series([4, -7, 3, 3, -5, 2, -1, 2, 1, 0])  # close to a over every session
    c = _series([None] * 7 + [-1, -2, 1])  # perfectly against a, but over three sessions
    reading = P.portfolio({"a": a, "b": b, "c": c}, start=START, end=END, min_periods=5)
    top = P.headline(reading, "window")["top_pair"]
    assert (top["a"], top["b"], top["periods"]) == ("a", "b", 10)
    assert (
        P.headline(P.portfolio({"a": a, "c": c}, start=START, end=END, min_periods=5), "window")["top_pair"]
        is None
    )


def test_a_window_reads_only_its_trades_and_still_names_one_it_cannot_place():
    from datetime import datetime

    from cherrypick.core.portfolio import openrisk

    def at(day, hour):
        return datetime.fromisoformat(f"{day}T{hour:02d}:00:00-04:00")

    intervals = {
        "a": [
            {"start": at(DAYS[1], 10), "end": at(DAYS[1], 15), "risk": 100.0, "whole_session": False},
            {"start": at(DAYS[6], 10), "end": at(DAYS[6], 15), "risk": 200.0, "whole_session": False},
            {"start": None, "end": None, "risk": 50.0, "whole_session": True},  # no time, no session
        ]
    }
    out = openrisk.open_risk(intervals, start=DAYS[4], end=END)
    assert out["sessions"] == 1 and out["peaks"]["max"] == 200.0  # DAYS[1]'s trade is before it
    assert out["unmeasured"] == {"a": 1} and out["floor"]


def test_a_window_date_that_is_no_calendar_day_is_an_error_not_a_traceback(tmp_path, capsys):
    db = _ledger(tmp_path, [("a", DAYS[1], 5.0)])
    code = cli.main(["read", "--manifest", _manifest(db, "a"), "--start", START, "--from", "2026-13-45"])
    doc = json.loads(capsys.readouterr().out)
    assert code == 1 and doc["ok"] is False and doc["error"].startswith("window:")
