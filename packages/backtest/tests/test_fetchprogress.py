"""The progress a keyed fetch shares (`fetchprogress.py`): the whole list split by symbol, the held
requests skipped, one count per handled request, a note on a stop, a file that ends `failed` on an
abort or an exception."""

from __future__ import annotations

import json

import pytest
from cherrypick.core import progress

from cherrypick.backtest import fetchprogress

KEYS = [("AAPL", "2026-11-02"), ("AAPL", "2026-11-03"), ("DAL", "2026-11-02")]


def _file(job):
    [path] = list(progress.progress_dir().glob(f"{job}-*.json"))
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_whole_list_is_split_by_symbol_and_the_held_requests_are_skipped():
    with fetchprogress.track("a-fetch", "requests", "windows", KEYS, KEYS[:1]) as progress_:
        progress_.advance(KEYS[1])
    doc = _file("a-fetch")
    (phase,) = doc["phases"]
    assert (phase["done"], phase["total"], phase["skipped"], phase["unit"]) == (2, 3, 1, "windows")
    assert phase["by"] == {"AAPL": {"done": 2, "total": 2}, "DAL": {"done": 0, "total": 1}}
    assert phase["current"] == "AAPL 2026-11-03" and doc["state"] == "done"


def test_a_stop_leaves_a_note():
    with fetchprogress.track("stopped-fetch", "requests", "windows", KEYS) as progress_:
        progress_.end(stopped=True)
    doc = _file("stopped-fetch")
    assert doc["note"] == fetchprogress.STOPPED and doc["state"] == "done"


def test_an_abort_ends_the_file_failed():
    with fetchprogress.track("aborted-fetch", "requests", "windows", KEYS) as progress_:
        progress_.end(aborted=True)
    assert _file("aborted-fetch")["state"] == "failed"


def test_an_exception_ends_the_file_failed_and_goes_on_up():
    with pytest.raises(RuntimeError), fetchprogress.track("broken-fetch", "requests", "windows", KEYS):
        raise RuntimeError("boom")
    assert _file("broken-fetch")["state"] == "failed"


def test_a_fetch_names_its_own_symbol_and_current():
    keys = [{"sym": "SPXW", "n": 1}]
    with fetchprogress.track(
        "keyed-fetch",
        "spans",
        "spans",
        keys,
        symbol_of=lambda k: k["sym"],
        current_of=lambda k: f"span {k['n']}",
    ) as progress_:
        progress_.advance(keys[0])
    phase = _file("keyed-fetch")["phases"][0]
    assert list(phase["by"]) == ["SPXW"] and phase["current"] == "span 1"
