"""The long run beside a study's verdict (#1770): each arm year by year over the parts its verdict
read, with the sessions it traded, its net, its worst drawdown and the market that year. Never judged."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from cherrypick.backtest.study import longrun
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.rule import NOT_READ


def _row(day: str, net: float) -> dict:
    return {"date": day, "net": net}


def _block(*verdicts: str, splits=("2023-01-01",)) -> dict:
    bounds = [None, *splits, None]
    parts = [{"from": bounds[i], "before": bounds[i + 1], "verdict": v} for i, v in enumerate(verdicts)]
    return {"arms": {"a": {"parts": parts}}}


#: SPY closes: 2021 from 100 to 120 (rising), 2022 to 96 (falling), 2023 to 98 (flat).
CLOSES = {
    "2020-12-31": 100.0,
    "2021-06-01": 110.0,
    "2021-12-31": 120.0,
    "2022-12-30": 96.0,
    "2023-12-29": 98.0,
}
VIX = {"2021-03-01": 14.0, "2021-09-01": 15.0, "2022-03-01": 30.0, "2022-09-01": 25.0, "2023-06-01": 19.0}


@pytest.mark.parametrize(
    "year, words",
    [(2021, "rising, calm"), (2022, "falling, volatile"), (2023, "flat"), (2019, None)],
)
def test_each_year_is_worded_from_its_return_and_its_mean_vix(year, words):
    assert longrun.market_words(year, CLOSES, VIX) == words


def test_a_year_with_no_close_before_it_is_measured_from_its_first():
    assert longrun.market_words(2021, {"2021-01-04": 100.0, "2021-12-31": 104.0}, {}) == "flat"
    assert longrun.market_words(2021, {"2021-01-04": 100.0, "2021-12-31": 110.0}, {}) == "rising"


@pytest.mark.parametrize(
    "last, mean, words",
    [
        (97.0, 16.0, "flat"),
        (94.0, 15.9, "falling, calm"),
        (104.0, 22.0, "flat"),
        (106.0, 22.1, "rising, volatile"),
    ],
)
def test_the_thresholds_are_strict(last, mean, words):
    # A fall inside 5% is flat; a mean of exactly 16 is not calm, nor exactly 22 volatile.
    closes = {"2020-12-31": 100.0, "2021-12-31": last}
    assert longrun.market_words(2021, closes, {"2021-06-01": mean}) == words


def _days(start: str, end: str, weekdays: set[int]) -> list[str]:
    d, out = date.fromisoformat(start), []
    while d <= date.fromisoformat(end):
        if d.weekday() in weekdays:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def test_the_sessions_hold_the_weekdays_traded_and_where_the_run_starts_and_ends():
    assert longrun.sessions(["2020-01-06", "2020-01-08", "2020-01-10"], True, False, set()) == {
        "weekdays": ["Mon", "Wed", "Fri"], "from": None, "to": None,
    }  # fmt: skip
    assert longrun.sessions(["2020-03-02", "2020-03-04"], True, False, set())["from"] == "2020-03-02"
    assert longrun.sessions(["2026-01-05", "2026-12-04"], False, True, {0, 4}) == {
        "weekdays": ["Mon", "Fri"], "from": None, "to": "2026-12-04",
    }  # fmt: skip
    # A later year that starts after January with no weekday new to the run began nothing.
    assert longrun.sessions(["2023-03-06", "2023-03-08"], False, False, {0, 2})["from"] is None


def test_a_year_whose_index_added_expiries_says_from_when_its_coverage_widened():
    # Mon/Wed/Fri until the index listed Tuesday and Thursday expiries in May 2022.
    mwf = {0, 2, 4}
    rows = [
        _row(d, 1)
        for d in _days("2021-01-04", "2022-04-29", mwf) + _days("2022-05-02", "2022-12-30", set(range(5)))
    ]
    years = longrun.long_run(_block("pass"), {"a": rows}, [], market=({}, {}))["arms"]["a"]["years"]
    assert [(y["year"], y["sessions"]) for y in years] == [
        (2021, {"weekdays": ["Mon", "Wed", "Fri"], "from": None, "to": None}),
        (2022, {"weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri"], "from": "2022-05-05", "to": "2022-12-30"}),
    ]


def test_coverage_widens_on_the_last_weekday_new_to_the_run():
    # Tuesdays join in January, Thursdays only in May: the year is covered from May.
    assert (
        longrun.sessions(["2022-01-04", "2022-01-05", "2022-05-05"], False, False, {0, 2, 4})["from"]
        == "2022-05-05"
    )
    # The run's first year starts at its first trade, whatever weekday comes later.
    assert longrun.sessions(["2021-01-04", "2021-03-04"], True, False, set())["from"] is None


def test_a_weekday_the_run_traded_in_any_earlier_year_is_not_new():
    # Mondays in 2021, a Tuesday in 2022, then Mondays again from March 2023: nothing widened in 2023.
    rows = [_row(d, 1) for d in ["2021-01-04", "2022-01-04", "2023-03-06", "2023-03-13"]]
    years = longrun.long_run(_block("pass"), {"a": rows}, [], market=({}, {}))["arms"]["a"]["years"]
    assert [y["sessions"]["from"] for y in years] == [None, None, None]


def test_trades_in_any_order_are_read_in_entry_order():
    rows = [
        _row("2021-03-02", -50),
        _row("2021-03-01", 100),
        _row("2021-03-03", 0.1),
        _row("2021-03-04", 0.2),
    ]
    table = longrun.long_run(_block("pass"), {"a": rows}, [], market=({}, {}))["arms"]["a"]
    assert table["years"][0]["drawdown"] == -50.0 and table["years"][0]["sessions"]["from"] == "2021-03-01"
    assert table["all"]["from"] == "2021-03-01" and table["all"]["net"] == 50.3


def test_net_is_given_to_the_cent():
    rows = [_row("2021-03-01", 0.1), _row("2021-03-02", 0.2)]
    assert (
        longrun.long_run(_block("pass"), {"a": rows}, [], market=({}, {}))["arms"]["a"]["all"]["net"] == 0.3
    )


def test_a_sparse_arm_says_from_only_for_a_weekday_new_to_the_run():
    rows = [_row(d, 1) for d in ["2021-02-01", "2021-03-03", "2022-04-04", "2022-06-08", "2022-07-05"]]
    years = longrun.long_run(_block("pass"), {"a": rows}, [], market=({}, {}))["arms"]["a"]["years"]
    assert [y["sessions"]["from"] for y in years] == ["2021-02-01", "2022-07-05"]


def test_each_year_and_the_whole_run_carry_net_and_the_worst_drawdown():
    rows = [_row("2021-03-01", 100), _row("2021-04-01", -150), _row("2021-05-03", 30),
            _row("2022-10-03", -40), _row("2022-11-01", -20), _row("2022-12-30", 70)]  # fmt: skip
    out = longrun.long_run(_block("pass"), {"a": rows}, [], market=(CLOSES, VIX))
    assert out["reported"] == "beside the verdict, never judged" and out["market"] == "SPY"
    table = out["arms"]["a"]
    assert [(y["year"], y["n"], y["net"], y["drawdown"], y["market"]) for y in table["years"]] == [
        (2021, 3, -20.0, -150.0, "rising, calm"),
        (2022, 3, 10.0, -60.0, "falling, volatile"),
    ]
    assert table["all"] == {
        "years": 2, "n": 6, "net": -10.0, "drawdown": -180.0, "from": "2021-03-01", "to": "2022-12-30",
    }  # fmt: skip
    assert table["years"][0]["sessions"] == {"weekdays": ["Mon", "Thu"], "from": "2021-03-01", "to": None}
    assert table["left_out"] == []


def test_a_year_that_never_fell_has_no_drawdown():
    out = longrun.long_run(_block("pass"), {"a": [_row("2021-03-01", 5), _row("2021-03-02", 5)]}, [],
                           market=({}, {}))  # fmt: skip
    year = out["arms"]["a"]["years"][0]
    assert year["drawdown"] == 0.0 and year["market"] is None


def test_a_holdout_the_verdict_left_unread_is_never_in_the_table():
    rows = [_row("2022-06-01", 10), _row("2023-06-01", 999)]
    out = longrun.long_run(_block("fail", NOT_READ), {"a": rows}, ["2023-01-01"], market=(CLOSES, VIX))
    table = out["arms"]["a"]
    assert [y["year"] for y in table["years"]] == [2022] and table["all"]["net"] == 10.0
    assert table["left_out"] == [{"from": "2023-01-01", "before": None}]


def test_a_holdout_a_design_pass_opened_is_in_the_table():
    rows = [_row("2022-06-01", 10), _row("2023-06-01", 5)]
    out = longrun.long_run(_block("pass", "fail"), {"a": rows}, ["2023-01-01"], market=(CLOSES, VIX))
    assert [y["year"] for y in out["arms"]["a"]["years"]] == [2022, 2023]


def test_an_arm_with_no_trade_read_has_an_empty_table():
    out = longrun.long_run(_block("no verdict"), {"a": []}, [], market=(CLOSES, VIX))
    assert out["arms"]["a"] == {"years": [], "all": None, "left_out": []}


def test_the_market_is_read_from_this_machines_stores(tmp_path, monkeypatch):
    db = tmp_path / "technicals" / "history.db"
    db.parent.mkdir()
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE bars (symbol TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL)")
    bars = [("SPY", "2020-12-31", 100.0), ("SPY", "2021-12-31 00:00:00", 120.0), ("SPY", "2021-12-30", 0.0),
            ("QQQ", "2021-12-31", 1.0)]  # fmt: skip
    conn.executemany("INSERT INTO bars VALUES (?, ?, 0, 0, 0, ?)", bars)
    conn.commit()
    conn.close()
    monkeypatch.setattr(longrun.home, "data_dir", lambda name, env=None: tmp_path / name)
    monkeypatch.setattr(
        longrun.volindex, "closes", lambda index: {"2021-06-01": 14.0} if index == "VIX" else {}
    )
    out = longrun.long_run(_block("pass"), {"a": [_row("2021-12-31", 1)]}, [])
    assert out["arms"]["a"]["years"][0]["market"] == "rising, calm"
    assert longrun.market_closes("SPY") == {"2020-12-31": 100.0, "2021-12-31": 120.0}


def test_the_stock_history_is_found_where_the_technicals_store_is_kept(tmp_path, monkeypatch):
    db = tmp_path / "elsewhere" / "history.db"
    db.parent.mkdir()
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE bars (symbol TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL)")
    conn.execute("INSERT INTO bars VALUES ('SPY', '2021-12-31', 0, 0, 0, 120.0)")
    conn.commit()
    conn.close()
    monkeypatch.setenv("TECHNICALS_DATA_DIR", str(db.parent))
    assert longrun.market_closes() == {"2021-12-31": 120.0}


def test_a_history_file_that_cannot_be_opened_says_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(longrun.home, "data_dir", lambda name, env=None: tmp_path / name)
    (tmp_path / "technicals" / "history.db").mkdir(parents=True)  # a folder where the file should be
    assert longrun.market_closes() == {}


def test_without_the_stores_the_market_says_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(longrun.home, "data_dir", lambda name, env=None: tmp_path / name)
    assert longrun.market_closes() == {}
    db = tmp_path / "technicals" / "history.db"
    db.parent.mkdir()
    sqlite3.connect(db).close()  # a history file with no bars yet
    assert longrun.market_closes() == {}


def test_the_market_is_read_only_to_the_runs_last_trade():
    # A store that grew after the study's window does not move its words.
    closes = {"2021-12-31": 100.0, "2022-03-01": 101.0, "2022-11-30": 80.0}
    vix = {"2022-03-01": 14.0, "2022-11-30": 40.0}
    out = longrun.long_run(_block("pass"), {"a": [_row("2022-03-01", 1)]}, [], market=(closes, vix))
    assert out["arms"]["a"]["years"][0]["market"] == "flat, calm"


def test_the_kit_offers_it_beside_its_other_tail_steps():
    assert study_run.long_run is longrun.long_run


# --- against bills, under the yearly rule (#1771) ----------------------------------------------------


def _weekly(
    y: int, mean: float, n: int = 30, start: tuple[int, int] = (1, 5), rate: float = 0.0
) -> list[dict]:
    """`n` weekly trades from `start` in year `y`, each netting `mean` on a dollar of buying power, with
    bills paying `rate` a year."""
    d0 = date(y, *start)
    return [
        {"date": (d0 + timedelta(days=7 * i)).isoformat(), "net": mean, "bp": 1.0, "days": 7, "rate": rate}
        for i in range(n)
    ]


YEARLY_RULE = {
    "t_bar": 2.0,
    "min_n": 80,
    "tail": {"per_year": "sample", "resamples": 200, "seed": 7},
    "delta": False,
    "splits": "yearly",
    "years": {
        "declared": "2026-03-02",
        "min_trades": 20,
        "baseline": "control",
        "forward": {"sessions": 40, "min_trades": 10, "kill_z": -2.0, "drift_z": -1.0},
    },
}


def _yearly_run():
    from cherrypick.backtest.study import rule as kit_rule

    up, down = 4.0, -1.0
    # The control lost 2021 and 2022, the hard years. 2026 has 8 trades before the declaration (under
    # the floor) and its forward trades after it, which the verdict leaves unread.
    control = [
        *_weekly(2020, up),
        *_weekly(2021, down),
        *_weekly(2022, down),
        *[r for y in range(2023, 2026) for r in _weekly(y, up)],
    ]
    wide = [
        *_weekly(2020, up), *_weekly(2021, up), *_weekly(2022, down),
        # 2023 nets above zero but under the bill a week at 5% (about $0.0010 on a dollar): fell short.
        *_weekly(2023, 0.0005, rate=0.05),
        *_weekly(2024, up, n=15), *_weekly(2025, up),
        *_weekly(2026, up, n=8), *_weekly(2026, up, start=(3, 9)),
    ]  # fmt: skip
    # Two more: one that held most years and neither hard one, and one that held under half.
    calm = [*_weekly(2020, up), *_weekly(2021, down), *_weekly(2022, down), *_weekly(2023, up),
            *_weekly(2024, up), *_weekly(2025, up)]  # fmt: skip
    narrow = [
        *[r for y in range(2020, 2024) for r in _weekly(y, down)],
        *_weekly(2024, up),
        *_weekly(2025, up),
    ]
    arms = {"control": control, "wide": wide, "calm": calm, "narrow": narrow}
    return kit_rule.evaluate(YEARLY_RULE, arms), arms


def test_each_year_of_a_yearly_study_is_shown_against_bills():
    block, arms = _yearly_run()
    doc = longrun.long_run(block, arms, market=({}, {}))
    wide = doc["arms"]["wide"]
    against = {y["year"]: y["bills"] for y in wide["years"]}
    assert against == {
        2020: {"held": True, "counted": True, "hard": False},
        2021: {"held": True, "counted": True, "hard": True},
        2022: {"held": False, "counted": True, "hard": True},
        2023: {"held": False, "counted": True, "hard": False},
        2024: {"held": True, "counted": False, "hard": False},
        2025: {"held": True, "counted": True, "hard": False},
        2026: {"held": True, "counted": False, "hard": False},
    }
    assert wide["all"]["bills"] == {"counted": 5, "held": 3, "majority": True, "hard": 2, "hard_held": 1}
    calm, narrow = doc["arms"]["calm"]["all"]["bills"], doc["arms"]["narrow"]["all"]["bills"]
    assert calm == {"counted": 6, "held": 4, "majority": True, "hard": 2, "hard_held": 0}
    assert narrow == {"counted": 6, "held": 2, "majority": False, "hard": 2, "hard_held": 0}
    assert next(y for y in wide["years"] if y["year"] == 2023)["net"] > 0, "a year above zero can fall short"
    assert doc["bills"] == {"baseline": "control", "min_trades": 20}
    # Only the history: the forward trades from the declaration on are not in 2026's row.
    assert next(y for y in wide["years"] if y["year"] == 2026)["n"] == 8


def test_the_yearly_table_and_what_is_reported_are_cut_where_the_block_was():
    # A script passes RULE["splits"], which under the yearly rule is the word, not dates.
    block, arms = _yearly_run()
    cut = longrun.long_run(block, arms, block["splits"], market=({}, {}))
    assert longrun.long_run(block, arms, "yearly", market=({}, {})) == cut
    assert longrun.long_run(block, arms, market=({}, {})) == cut
    # A list that is not the block's own (a stale one) cannot re-number a yearly block's parts.
    assert longrun.long_run(block, arms, ["2026-03-02"], market=({}, {})) == cut
    counts = study_run.reported_beside(block, arms, "yearly", lambda rows: len(rows))
    # The history's trades only: the forward part from the declaration is unread.
    assert counts == {"control": 180, "wide": 173, "calm": 180, "narrow": 180}


def test_a_study_under_dated_splits_has_no_bills():
    arms = {"a": [_row("2022-06-01", 10.0), _row("2023-06-01", 5.0)]}
    block = {**_block("pass", "pass"), "rule": {"splits": ["2023-01-01"]}}
    doc = longrun.long_run(block, arms, market=({}, {}))
    assert "bills" not in doc and "bills" not in doc["arms"]["a"]["all"]
    assert all("bills" not in y for y in doc["arms"]["a"]["years"])
    assert doc == longrun.long_run(block, arms, ["2023-01-01"], market=({}, {}))
