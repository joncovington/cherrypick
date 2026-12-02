"""core.excursions.store: MEIC's excursions priced once by the nightly job, read from the store by
the page.

The guards, each broken on purpose while this was written: a record the job has not priced is
counted as not priced yet, never dropped; a priced condor is not priced again; a pricer version
change, or a condor settled again, prices it again; a stored refusal is tried again on every run;
and the ledger is never written.
"""

from __future__ import annotations

import argparse
import hashlib
from contextlib import contextmanager

from test_excursions_quote_history import DAY, MEIC_QUOTES, _history, _meic

from cherrypick.core import excursions, ledgers
from cherrypick.core.db import connect_ro
from cherrypick.core.excursions import __main__ as cli
from cherrypick.core.excursions import store

REC = {
    "position_id": "M",
    "arm": "a",
    "symbol": "SPX",
    "session": DAY,
    "exit_time": "16:00",
    "gross_pnl": -80.0,
}


def _ledger(tmp_path):
    _meic(tmp_path).close()
    return tmp_path / "meic.db"


def _price(tmp_path, records, hist, where=None):
    db = _ledger(tmp_path) if not (tmp_path / "meic.db").exists() else tmp_path / "meic.db"
    conn = connect_ro(db)
    try:
        return store.price_ledger(
            conn, "meic_ic", records, db=db, store=where or tmp_path / "store.db", history_db=hist
        )
    finally:
        conn.close()


def _read(tmp_path, records):
    price, stored = store.pricer_for("meic_ic", tmp_path / "meic.db", tmp_path / "store.db")
    return excursions.positions(None, "meic_ic", records, price=price), stored["priced_at"]


def test_a_priced_condor_reads_from_the_store_as_it_would_be_priced(tmp_path):
    hist = _history(tmp_path, MEIC_QUOTES)
    assert _price(tmp_path, [REC], hist) == {"records": 1, "priced": 1, "not_priced": 0, "kept": 0}
    direct = excursions.positions(connect_ro(tmp_path / "meic.db"), "meic_ic", [REC], history_db=hist)
    out, last = _read(tmp_path, [REC])
    assert out == direct and out["positions"][0]["mae"] == -90.0 and last is not None


def test_a_record_the_job_has_not_priced_is_counted_not_dropped(tmp_path):
    _price(tmp_path, [REC], _history(tmp_path, MEIC_QUOTES))
    later = {**REC, "position_id": "M2"}
    out, _ = _read(tmp_path, [REC, later])
    assert len(out["positions"]) == 1 and out["not_priced"] == {store.NOT_PRICED_YET: 1}


def test_with_no_store_every_record_is_not_priced_yet(tmp_path):
    _ledger(tmp_path)
    out, last = _read(tmp_path, [REC])
    assert out["not_priced"] == {store.NOT_PRICED_YET: 1} and last is None


def test_a_priced_condor_is_not_priced_again(tmp_path, monkeypatch):
    hist = _history(tmp_path, MEIC_QUOTES)
    _price(tmp_path, [REC], hist)
    calls = []
    real = store.price_one
    monkeypatch.setattr(store, "price_one", lambda *a: calls.append(a) or real(*a))
    assert _price(tmp_path, [REC], hist)["kept"] == 1 and calls == []


def test_a_pricer_version_change_prices_it_again(tmp_path, monkeypatch):
    hist = _history(tmp_path, MEIC_QUOTES)
    _price(tmp_path, [REC], hist)
    monkeypatch.setattr(store, "PRICER_VERSION", store.PRICER_VERSION + 1)
    assert _read(tmp_path, [REC])[0]["not_priced"] == {store.NOT_PRICED_YET: 1}
    assert _price(tmp_path, [REC], hist)["priced"] == 1
    assert len(_read(tmp_path, [REC])[0]["positions"]) == 1


def test_a_condor_settled_again_is_priced_again(tmp_path):
    hist = _history(tmp_path, MEIC_QUOTES)
    _price(tmp_path, [REC], hist)
    resettled = {**REC, "gross_pnl": -75.0}
    assert _read(tmp_path, [resettled])[0]["not_priced"] == {store.NOT_PRICED_YET: 1}
    assert _price(tmp_path, [resettled], hist)["priced"] == 1


def test_a_stored_refusal_reads_its_reason_and_is_tried_again_every_run(tmp_path):
    empty = _history(tmp_path, {})
    assert _price(tmp_path, [REC], empty)["not_priced"] == 1
    out, _ = _read(tmp_path, [REC])
    assert out["positions"] == [] and list(out["not_priced"]) != [store.NOT_PRICED_YET]
    # The recording gap filled later: the next run prices it.
    (tmp_path / "gex_history.db").unlink()
    assert _price(tmp_path, [REC], _history(tmp_path, MEIC_QUOTES))["priced"] == 1


def test_a_store_file_with_no_table_reads_as_empty_and_the_next_run_fills_it(tmp_path):
    _ledger(tmp_path)
    (tmp_path / "store.db").write_bytes(b"")
    assert _read(tmp_path, [REC])[0]["not_priced"] == {store.NOT_PRICED_YET: 1}
    assert _price(tmp_path, [REC], _history(tmp_path, MEIC_QUOTES))["priced"] == 1


def test_the_ledger_is_never_written(tmp_path):
    db = _ledger(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    _price(tmp_path, [REC], _history(tmp_path, MEIC_QUOTES))
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    assert not (tmp_path / "meic.db-journal").exists()


def _window_of(records):
    @contextmanager
    def window(db, schema, start=None, end=None, era=None):
        conn = connect_ro(db)
        try:
            yield conn, records
        finally:
            conn.close()

    return window


def test_price_skips_a_ledger_that_is_not_there_and_list_reads_the_store(tmp_path, monkeypatch):
    hist = _history(tmp_path, MEIC_QUOTES)
    db = _ledger(tmp_path)
    monkeypatch.setattr(ledgers, "open_window", _window_of([REC]))
    args = argparse.Namespace(
        schema="meic_ic",
        db=[str(db), str(tmp_path / "none.db")],
        store=str(tmp_path / "s.db"),
        history_db=hist,
    )
    out = cli.cmd_price(args)
    assert out["ok"] and out["ledgers"][0]["priced"] == 1
    assert out["ledgers"][1] == {"db": str(tmp_path / "none.db"), "skipped": "no ledger at this path"}
    ls = argparse.Namespace(
        db=str(db), schema="meic_ic", start=None, end=None, era=None, store=str(tmp_path / "s.db")
    )
    listed = cli.cmd_list(ls)
    assert [p["mae"] for p in listed["positions"]] == [-90.0]
    assert listed["stored"]["store"] == str(tmp_path / "s.db") and listed["stored"]["priced_at"]
