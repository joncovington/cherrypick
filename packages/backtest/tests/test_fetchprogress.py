"""The progress a fetch shares (`fetchprogress.py`): the whole list split by symbol, the held units
skipped, one count per handled unit, a note on a stop, a file that ends `failed` on an abort or an
exception."""

from __future__ import annotations

import json

import pytest
from cherrypick.core import progress

from cherrypick.backtest import fetchprogress

SYMBOLS = ["AAPL", "AAPL", "DAL"]


def _file(job):
    [path] = list(progress.progress_dir().glob(f"{job}-*.json"))
    return json.loads(path.read_text(encoding="utf-8"))


def _run(job, report, symbols=SYMBOLS, held=("AAPL",)):
    with fetchprogress.track(job, "requests", "windows", symbols, held, report) as progress_:
        progress_.advance("AAPL", "AAPL 2026-11-03")
    return _file(job)


def test_the_whole_list_is_split_by_symbol_and_the_held_units_are_skipped():
    doc = _run("a-fetch", {})
    (phase,) = doc["phases"]
    assert (phase["done"], phase["total"], phase["skipped"], phase["unit"]) == (2, 3, 1, "windows")
    assert phase["by"] == {"AAPL": {"done": 2, "total": 2}, "DAL": {"done": 0, "total": 1}}
    assert phase["current"] == "AAPL 2026-11-03" and doc["state"] == "done" and doc["note"] is None


def test_a_stopped_report_leaves_a_note():
    doc = _run("stopped-fetch", {"stopped": True})
    assert doc["note"] == fetchprogress.STOPPED and doc["state"] == "done"


def test_an_aborted_report_ends_the_file_failed():
    assert _run("aborted-fetch", {"aborted": "unauthenticated: another login"})["state"] == "failed"


def test_an_exception_ends_the_file_failed_and_goes_on_up():
    with (
        pytest.raises(RuntimeError),
        fetchprogress.track("broken-fetch", "requests", "windows", SYMBOLS, (), {}),
    ):
        raise RuntimeError("boom")
    assert _file("broken-fetch")["state"] == "failed"


def test_the_report_is_read_when_the_block_ends_not_when_it_opens_and_an_abort_is_not_a_stop():
    report: dict = {}
    with fetchprogress.track("late-fetch", "requests", "windows", SYMBOLS, (), report):
        report.update(stopped=True, aborted="unauthenticated: another login")
    doc = _file("late-fetch")
    assert doc["state"] == "failed" and doc["note"] is None
