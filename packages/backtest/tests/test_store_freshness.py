"""Which stores new studies read and are kept current, how far each has been answered, and the guard that
keeps a new study off the stores nothing refreshes (#1769). Invented stores only."""

from __future__ import annotations

import ast
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from cherrypick.core.clock import ET
from test_fetch import _settings

from cherrypick.backtest import __main__ as cli
from cherrypick.backtest import fullset, paths, readout, stores

REPO = Path(__file__).resolve().parents[3]


# --- which stores are refreshed -------------------------------------------------------------------


def test_the_refreshed_stores_are_the_nightly_store_and_everything_the_full_set_writes():
    full = {
        f(s) for s in fullset.SYMBOLS for f in (fullset.zero_store, fullset.near_store, fullset.mid_store)
    }
    added = {fullset.ADDED_ZERO, fullset.ADDED_NEAR, fullset.ADDED_MID}
    long = {fullset.long_store(s) for s in fullset.LONG_SYMBOLS}
    nightly = {"SPX-60s.db", "eod_chains.db", "open_interest.db", "stock_minutes.db"}
    assert stores.REFRESHED == nightly | full | added | long
    # A per-study store stays for reproducing a finished result and is not kept current.
    assert {"SPX-60s-wide.db", "flow.db", "intraday_chains.db", "SPX-15s.db"}.isdisjoint(stores.REFRESHED)


# --- the latest closed session ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "now, through",
    [
        (datetime(2026, 12, 4, 17, 0), "2026-12-04"),  # a Friday after the close
        (datetime(2026, 12, 4, 12, 0), "2026-12-03"),  # before it
        (datetime(2026, 12, 5, 10, 0), "2026-12-04"),  # Saturday
        (datetime(2026, 11, 27, 13, 30), "2026-11-27"),  # a half day, after its 13:00 close
        (datetime(2026, 11, 27, 12, 30), "2026-11-25"),  # before it; Thanksgiving is no session
    ],
)
def test_the_latest_closed_session_reads_the_days_own_close(now, through):
    assert stores.latest_closed(now.replace(tzinfo=ET)) == through


# --- how far each store is answered ----------------------------------------------------------------


def _row(file, tables, **more):
    return {"file": file, "refreshed": file in stores.REFRESHED, "present": True, "tables": tables, **more}


def _ledger(table, **last):
    return {table: {"rows": 1, "span": None, "symbols": {s: {"first": "2020-01-02", "last": d, "sessions": 1}
                                                           for s, d in last.items()}}}  # fmt: skip


def _judged(rows, through="2026-12-04", additions=None):
    return {r["file"]: r for r in stores.freshness(rows, through=through, additions=additions or {})}


def test_a_store_answered_through_the_last_session_or_the_one_before_is_fresh():
    rows = [
        _row("SPX-60s.db", _ledger("vendor_sessions", SPX="2026-12-04")),
        _row("GLD-near-1m.db", _ledger("intraday_chain_requests", GLD="2026-12-03")),
        _row("QQQ-mid-5m.db", _ledger("intraday_chain_requests", QQQ="2026-12-02")),
    ]
    out = _judged(rows)
    assert (out["SPX-60s.db"]["state"], out["SPX-60s.db"]["behind"]) == ("fresh", 0)
    assert (out["GLD-near-1m.db"]["state"], out["GLD-near-1m.db"]["behind"]) == ("fresh", 1)
    assert (out["QQQ-mid-5m.db"]["state"], out["QQQ-mid-5m.db"]["behind"]) == ("behind", 2)
    assert out["QQQ-mid-5m.db"]["last"] == "2026-12-02"


def test_a_day_with_no_same_day_expiry_counts_as_answered():
    tables = {
        **_ledger("vendor_sessions", GLD="2026-11-30"),
        **_ledger("vendor_unlisted_days", GLD="2026-12-04"),
    }
    out = _judged([_row("GLD-60s-full.db", tables)])
    assert out["GLD-60s-full.db"]["state"] == "fresh" and out["GLD-60s-full.db"]["last"] == "2026-12-04"


def test_a_shared_store_is_judged_on_the_full_sets_symbols_and_the_additions_only():
    roots = {r: "2026-12-04" for s in fullset.SYMBOLS for r in fullset.SPEC[s]["eod"]}
    eod = _row("eod_chains.db", _ledger("eod_chain_days", AAPL="2024-01-02", **roots))
    assert _judged([eod])["eod_chains.db"]["state"] == "fresh"  # a study's old name never counts
    # An addition with nothing fetched yet cannot be told; one behind is behind, by name.
    out = _judged([eod], additions={"ABC": {"from": "2024-01-02"}})["eod_chains.db"]
    assert out["state"] == "unknown" and out["symbols"]["ABC"] == {"last": None, "behind": None}
    eod = _row("eod_chains.db", _ledger("eod_chain_days", ABC="2026-11-20", **roots))
    out = _judged([eod], additions={"ABC": {"from": "2024-01-02"}})["eod_chains.db"]
    assert out["state"] == "behind" and out["last"] == "2026-11-20" and out["symbols"]["ABC"]["behind"] == 9
    oi = _row(
        "open_interest.db",
        _ledger("oi_days", **{fullset.SPEC[s]["root"]: "2026-12-04" for s in fullset.SYMBOLS}),
    )
    assert _judged([oi])["open_interest.db"]["state"] == "fresh"


def test_the_stock_store_is_judged_on_the_symbols_the_full_set_keeps_in_it():
    kept = {s: "2026-12-04" for s in fullset.STOCK_SYMBOLS}
    row = _row("stock_minutes.db", _ledger("stock_days", AAPL="2024-01-02", **kept))
    out = _judged([row])["stock_minutes.db"]
    assert out["state"] == "fresh" and set(out["symbols"]) == set(fullset.STOCK_SYMBOLS)  # AAPL never counts
    behind = _row(
        "stock_minutes.db", _ledger("stock_days", **{**kept, fullset.STOCK_SYMBOLS[0]: "2026-12-01"})
    )
    assert _judged([behind])["stock_minutes.db"]["state"] == "behind"
    missing = dict(list(kept.items())[1:])
    assert (
        _judged([_row("stock_minutes.db", _ledger("stock_days", **missing))])["stock_minutes.db"]["state"]
        == "unknown"
    )


def test_what_cannot_be_told_is_unknown_never_fresh_or_behind():
    out = _judged(
        [
            {"file": "SPX-near-1m.db", "refreshed": True, "present": False},
            _row(
                "SPX-mid-5m.db", {"intraday_chain_quotes": {"rows": 9, "span": ["2020-01-02", "2026-12-04"]}}
            ),
            _row("XSP-mid-5m.db", {}, error="database is locked"),
        ]
    )
    assert {f: r["state"] for f, r in out.items()} == {
        "SPX-near-1m.db": "unknown",
        "SPX-mid-5m.db": "unknown",
        "XSP-mid-5m.db": "unknown",
    }


def test_a_store_being_written_is_fresh_on_its_last_count_and_otherwise_unknown():
    # `pending`: the file changed since it was counted, so its count is how far it had got at least.
    fresh = _row("SPY-near-1m.db", _ledger("intraday_chain_requests", SPY="2026-12-04"), pending=True)
    late = _row("SPY-mid-5m.db", _ledger("intraday_chain_requests", SPY="2026-11-20"), pending=True)
    out = _judged([fresh, late])
    assert out["SPY-near-1m.db"]["state"] == "fresh" and out["SPY-mid-5m.db"]["state"] == "unknown"


def test_an_additions_store_is_not_judged_until_an_underlying_is_added_and_others_never():
    rows = [
        {"file": fullset.ADDED_NEAR, "refreshed": True, "present": False, "empty": True},
        _row("flow.db", _ledger("flow_days", SPY="2026-10-12")),
    ]
    assert _judged(rows) == {}


def test_a_shape_gives_each_symbols_last_day_with_no_same_day_expiry(tmp_path):
    db = tmp_path / "GLD-60s-full.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE vendor_unlisted_days (symbol TEXT, trade_date TEXT, root TEXT, fetched_at TEXT)"
    )
    conn.executemany(
        "INSERT INTO vendor_unlisted_days VALUES (?, ?, 'GLD', '')",
        [("GLD", "2026-12-01"), ("GLD", "2026-12-04"), ("TLT", "2026-11-30")],
    )
    conn.commit()
    conn.close()
    spans = stores._shape(db)["tables"]["vendor_unlisted_days"]["symbols"]
    assert spans["GLD"]["last"] == "2026-12-04" and spans["TLT"]["last"] == "2026-11-30"


# --- the guard: a new study reads only what is refreshed ----------------------------------------------


def _from_item() -> int:
    """The item from which the queue queues and records a study by itself (`studyautoqueue.AUTO_FROM`),
    read from the orchestrator's source: this package does not import it."""
    src = REPO / "packages" / "orchestrator" / "src" / "cherrypick" / "orchestrator" / "studyautoqueue.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    return next(
        ast.literal_eval(n.value)
        for n in tree.body
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "AUTO_FROM" for t in n.targets)
    )


def test_a_new_study_reads_only_the_stores_that_are_kept_current():
    item = re.compile(r"_item(\d+)\.py$")
    late = [
        p
        for p in sorted((REPO / "packages" / "backtest" / "scripts").glob("*_item*.py"))
        if (m := item.search(p.name)) and int(m.group(1)) >= _from_item()
    ]
    found = {p.name: stores.unrefreshed_reads(p.read_text(encoding="utf-8")) for p in late}
    assert {name: reads for name, reads in found.items() if reads} == {}


@pytest.mark.parametrize(
    "source, reads",
    [
        ('db = vendor / "SPX-60s-wide.db"\n', ["SPX-60s-wide.db"]),
        ('db = store.tagged(settings, "wide")\n', ["store tag wide"]),
        ('{"store_tag": "wide", "dataset": "QQQ"}\n', ["store tag wide"]),
        ('db = vendor / "eod_chains.db"\nfull = store.tagged(settings, "full")\n', []),
        ('db = vendor / "QQQ-near-1m.db"\n', []),
    ],
)
def test_the_guard_names_a_store_nothing_refreshes(source, reads):
    assert stores.unrefreshed_reads(source) == reads


# --- the reads ---------------------------------------------------------------------------------------


def test_the_overview_and_the_freshness_read_carry_each_refreshed_stores_state_without_counting(
    monkeypatch, capsys
):
    s = _settings()
    paths.vendor_dir(s).mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(stores, "_shape", lambda p: pytest.fail(f"the read counted {p.name}"))
    monkeypatch.setattr(stores, "latest_closed", lambda now: "2026-12-04")
    fresh = readout.overview(s)["inventory"]["freshness"]
    assert fresh["through"] == "2026-12-04"
    by = {r["file"]: r for r in fresh["stores"]}
    assert set(by) == stores.REFRESHED - stores.UNTIL_ADDED  # nothing added on this machine
    assert by["SPX-60s.db"]["state"] == "unknown"  # not on disk
    monkeypatch.setattr(cli.settings, "load", lambda _c: s)
    assert cli.main(["read", "freshness"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True and out["through"] == "2026-12-04" and len(out["stores"]) == len(by)


def test_a_store_not_on_disk_or_unreadable_is_unknown_whatever_its_last_count_said():
    tables = _ledger("intraday_chain_requests", SPX="2026-12-04")
    out = _judged(
        [
            {**_row("SPX-near-1m.db", tables), "present": False},
            _row("SPX-mid-5m.db", tables, error="database is locked"),
        ]
    )
    assert {f: r["state"] for f, r in out.items()} == {
        "SPX-near-1m.db": "unknown",
        "SPX-mid-5m.db": "unknown",
    }


def test_a_symbol_is_as_far_as_its_furthest_answered_table():
    # The sessions ledger is ahead of the days with no same-day expiry: the later of the two counts.
    tables = {
        **_ledger("vendor_sessions", GLD="2026-12-04"),
        **_ledger("vendor_unlisted_days", GLD="2026-11-20"),
    }
    assert _judged([_row("GLD-60s-full.db", tables)])["GLD-60s-full.db"]["last"] == "2026-12-04"


def test_open_interest_and_an_additions_store_are_judged_on_their_own_symbols_only():
    roots = {fullset.SPEC[s]["root"]: "2026-12-04" for s in fullset.SYMBOLS}
    oi = _row("open_interest.db", _ledger("oi_days", AAPL="2024-01-02", **roots))
    assert _judged([oi])["open_interest.db"]["state"] == "fresh"
    added = _row(fullset.ADDED_NEAR, _ledger("intraday_chain_requests", ABC="2026-12-04", OLD="2024-01-02"))
    out = _judged([added], additions={"ABC": {"from": "2024-01-02"}})[fullset.ADDED_NEAR]
    assert out["state"] == "fresh" and set(out["symbols"]) == {"ABC"}


def test_the_latest_closed_session_is_read_in_eastern_time():

    # 20:30 UTC on a December Friday is 15:30 ET: before the close, so the day before.
    assert stores.latest_closed(datetime(2026, 12, 4, 20, 30, tzinfo=UTC)) == "2026-12-03"


@pytest.mark.parametrize(
    "source, reads",
    [
        ('a = store.tagged(s, "added")\n', []),
        ('a = store.tagged(s, "wide")\nb = store.tagged(s, "wide")\n', ["store tag wide"]),
    ],
)
def test_the_full_sets_additions_tag_is_refreshed_and_a_tag_is_named_once(source, reads):
    assert stores.unrefreshed_reads(source) == reads


def test_the_read_judges_what_is_on_disk_and_the_recorded_additions_without_counting(monkeypatch):
    from cherrypick.backtest import fullsetadd

    s = _settings()
    vendor = paths.vendor_dir(s)
    vendor.mkdir(parents=True, exist_ok=True)
    sqlite3.connect(vendor / "GLD-near-1m.db").close()  # on disk, never counted: its count is pending
    monkeypatch.setattr(stores, "_shape", lambda p: pytest.fail(f"the read counted {p.name}"))
    monkeypatch.setattr(stores, "latest_closed", lambda now: "2026-12-04")
    monkeypatch.setattr(fullsetadd, "load", lambda where=None: {"ABC": {"from": "2024-01-02"}})
    fresh = readout.store_freshness(s)
    by = {r["file"]: r for r in fresh["stores"]}
    assert set(by) == stores.REFRESHED  # an underlying is added: its stores are judged too
    assert by["GLD-near-1m.db"]["state"] == "unknown"
    over = {r["file"]: r for r in readout.overview(s)["inventory"]["freshness"]["stores"]}
    assert set(over) == stores.REFRESHED


def test_a_store_of_one_underlying_is_judged_on_its_own_symbol_only():
    # A stray symbol in the ledger (an old fetch, a test row) never drags the store behind.
    spx = _row("SPX-60s.db", _ledger("vendor_sessions", SPX="2026-12-04", TLT="2024-01-02"))
    near = _row("SPX-near-1m.db", _ledger("intraday_chain_requests", SPXW="2026-12-04", SPX="2024-01-02"))
    out = _judged([spx, near])
    assert out["SPX-60s.db"]["state"] == "fresh" and set(out["SPX-60s.db"]["symbols"]) == {"SPX"}
    assert out["SPX-near-1m.db"]["state"] == "fresh" and set(out["SPX-near-1m.db"]["symbols"]) == {"SPXW"}


def test_every_refreshed_store_names_what_it_is_judged_on():
    added = {"ABC": {"from": "2024-01-02"}}
    assert all(stores.watched(f, added) for f in stores.REFRESHED)


def test_a_count_from_before_the_answered_tables_were_read_per_symbol_is_unknown():
    # A store counted before this change has its days with no same-day expiry without symbols.
    tables = {
        **_ledger("vendor_sessions", GLD="2026-11-30"),
        "vendor_unlisted_days": {"rows": 3, "span": ["2026-12-01", "2026-12-04"]},
    }
    assert _judged([_row("GLD-60s-full.db", tables)])["GLD-60s-full.db"]["state"] == "unknown"


@pytest.mark.parametrize(
    "source, reads",
    [
        ('a = store.tagged(load(cfg), "wide")\n', ["store tag wide"]),
        ('a = store.tagged(settings["x"], "wide")\n', ["store tag wide"]),
        ("a = store.tagged(settings, tag)\n", ["store tag not a literal"]),
        ('a = tagged(settings, tag="wide")\n', ["store tag wide"]),
    ],
)
def test_the_guard_reads_each_tag_as_the_code_passes_it(source, reads):
    assert stores.unrefreshed_reads(source) == reads


def test_a_freshness_that_cannot_be_read_leaves_the_inventory_whole(monkeypatch):
    s = _settings()
    paths.vendor_dir(s).mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(stores, "freshness", lambda *a, **k: (_ for _ in ()).throw(ValueError("bad day")))
    inv = readout.overview(s)["inventory"]
    assert inv["stores"] and inv["freshness"] == {"error": "bad day"}
