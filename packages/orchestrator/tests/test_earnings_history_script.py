"""The earnings history fetch's rules, on synthetic inputs.

`scripts/fetch_earnings_history.py` builds the file the console's earnings row opens into: each past
report's expected move against the reaction day's open, high, low and close. What it must get right:
Yahoo only fills a gap Dolt left, never lists a report twice; Yahoo's time of day reads as the right
timing; the window keeps a name until a week after its report; the prune removes only what the window
dropped; and the percentages run from the close before the report.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, date, datetime
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "fetch_earnings_history.py"


def _module():
    spec = importlib.util.spec_from_file_location("fetch_earnings_history", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


feh = _module()


def test_yahoo_after_the_close_and_before_the_open():
    assert feh.yahoo_timing(datetime(2026, 3, 5, 21, 0, tzinfo=UTC)) == "amc"  # 16:00 New York
    assert feh.yahoo_timing(datetime(2026, 3, 5, 11, 0, tzinfo=UTC)) == "bmo"  # 06:00 New York
    assert feh.yahoo_timing(datetime(2026, 3, 5, 17, 0, tzinfo=UTC)) is None  # 12:00, in the session


def test_yahoo_fills_only_a_report_dolt_lacks():
    dolt = [(date(2025, 12, 11), "amc"), (date(2026, 5, 28), "amc")]
    yahoo = [(date(2025, 12, 11), "amc"), (date(2026, 3, 5), "amc"), (date(2026, 5, 28), "amc")]
    merged = feh.merge_dates(dolt, yahoo)
    assert [(r["date"], r["source"]) for r in merged] == [
        (date(2025, 12, 11), "dolt"),
        (date(2026, 3, 5), "yahoo"),
        (date(2026, 5, 28), "dolt"),
    ]


def test_a_yahoo_date_near_a_dolt_report_is_the_same_report():
    # Yahoo listed COST's 2024 report a week after Dolt's: one report, kept as Dolt has it.
    merged = feh.merge_dates([(date(2024, 5, 30), "amc")], [(date(2024, 6, 6), "bmo")])
    assert merged == [{"date": date(2024, 5, 30), "timing": "amc", "source": "dolt"}]


def test_the_window_keeps_a_name_until_a_week_after_its_report():
    today = date(2026, 12, 11)
    calendars = {
        "2026-12-10": [{"symbol": "COST", "date": "2026-12-10"}, {"symbol": "ORCL", "date": "2026-12-14"}],
        # Reported four days ago: kept. Reported eight days ago: dropped.
        "2026-12-05": [
            {"symbol": "CRM", "date": "2026-12-07"},
            {"symbol": "EDGE", "date": "2026-12-04"},  # exactly seven days past: still kept
            {"symbol": "OLD", "date": "2026-12-03"},
        ],
        "2026-11-25": [{"symbol": "GONE", "date": "2026-12-20"}],  # a file older than the window
    }
    assert feh.window_symbols(calendars, today) == {"COST", "ORCL", "CRM", "EDGE"}


def test_the_prune_removes_only_what_the_window_dropped():
    assert feh.stale_files({"COST", "CRM", "NKE"}, {"COST", "ORCL"}) == ["CRM", "NKE"]
    assert feh.stale_files({"COST"}, {"COST"}) == []


REPORT = {"date": date(2026, 3, 5), "timing": "amc", "source": "yahoo"}
PRE = {"date": date(2026, 3, 5), "close": 1000.0}
BAR = {"date": date(2026, 3, 6), "open": 984.0, "high": 1020.0, "low": 970.0, "close": 1015.5}


def test_a_report_runs_from_the_close_before_it():
    row = feh.report_row(REPORT, PRE, BAR, {"expiration": "2026-03-20", "straddle_mid": 50.0})
    assert row["open_pct"] == -1.6
    assert row["high_pct"] == 2.0
    assert row["low_pct"] == -3.0
    assert row["close_pct"] == 1.55
    assert row["straddle_pct"] == 5.0  # the full straddle, 50 / 1000, as the broker shows it
    assert row["expiration"] == "2026-03-20"
    assert row["source"] == "yahoo"


def test_no_chain_row_means_no_expected_move_but_the_prices_stand():
    row = feh.report_row(REPORT, PRE, BAR, None)
    assert row["straddle_pct"] is None and row["close_pct"] == 1.55


def test_an_unknown_timing_is_listed_without_a_reaction():
    row = feh.report_row({**REPORT, "timing": None}, None, None, None)
    assert row["skipped"] == "timing unknown" and "close_pct" not in row
