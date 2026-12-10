"""The shared study helpers (#2000), each pinned to the recorded script it was copied from. Stubs and
invented quotes only; no store is read."""

from __future__ import annotations

import importlib.util
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import treasury

from cherrypick.backtest import paths, settings
from cherrypick.backtest.study import common

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


i92 = _script("premium_filters_item92")
i122 = _script("em_put_spread_item122")
i127 = _script("ivr_single_names_item127")


def test_out_dir_is_item_122s(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "results_dir", lambda: tmp_path / "results")
    got = common.out_dir(122)
    assert got == i122.out_dir()
    assert got.is_dir()
    assert common.out_dir(7) == tmp_path / "results" / "research" / "item7"


def _yields(table):
    def yield_before(session, tenor):
        assert tenor == "3m"
        return table.get(session)

    return yield_before


S_FRESH, S_EDGE, S_STALE, S_NONE = "2024-03-15", "2024-03-20", "2024-03-18", "2024-03-19"
YIELDS = {
    S_FRESH: (date(2024, 3, 14), 5.2),
    S_EDGE: (date(2024, 3, 20) - timedelta(days=10), 5.3),  # exactly 10 days back: still fresh
    S_STALE: (date(2024, 3, 18) - timedelta(days=11), 5.1),
}


def test_rate_reader_is_item_92s_fresh_stale_and_none(monkeypatch):
    monkeypatch.setattr(treasury, "yield_before", _yields(YIELDS))
    mine, theirs = common.rate_reader(10), i92.rate_reader()
    assert mine(S_FRESH) == theirs(S_FRESH) == pytest.approx(0.052)
    assert mine(S_EDGE) == theirs(S_EDGE) == pytest.approx(0.053)
    for session in (S_STALE, S_NONE):
        with pytest.raises(SystemExit) as a:
            mine(session)
        with pytest.raises(SystemExit) as b:
            theirs(session)
        assert str(a.value) == str(b.value)


def test_rate_reader_takes_its_staleness_and_asks_once_per_session(monkeypatch):
    asked = []

    def yield_before(session, tenor):
        asked.append(session)
        return YIELDS.get(session)

    monkeypatch.setattr(treasury, "yield_before", yield_before)
    loose = common.rate_reader(11)
    assert loose(S_STALE) == pytest.approx(0.051)  # 11 days back, inside 11
    loose(S_STALE)
    assert asked == [S_STALE]
    with pytest.raises(TypeError):
        common.rate_reader()  # no default: a declaration fixes it


QUOTES = [
    None,
    {},
    {"bid": 0.0, "ask": 0.05},  # zero bid allowed
    {"bid": 0.0, "ask": 0.0},  # nothing offered
    {"bid": None, "ask": 0.5},  # missing side
    {"bid": 0.3, "ask": None},
    {"bid": 0.6, "ask": 0.5},  # crossed
    {"bid": -0.1, "ask": 0.5},
    {"bid": 1.2, "ask": 1.25},
    {"bid": 1.2, "ask": 1.2},  # locked
]


@pytest.mark.parametrize("q", QUOTES)
def test_two_sided_is_item_122s(q):
    assert common.two_sided(q) == bool(i122.two_sided(q))
    assert isinstance(common.two_sided(q), bool)


def test_chain_store_opens_item_127s_file_read_only(tmp_path, monkeypatch):
    sqlite3.connect(tmp_path / "eod_chains.db").close()  # an empty file of the store's name, not the store
    monkeypatch.setattr(settings, "load", lambda: object())
    monkeypatch.setattr(paths, "vendor_dir", lambda s: tmp_path)

    def where(conn):
        return [r[2] for r in conn.execute("PRAGMA database_list")]

    mine, theirs = common.chain_store(), i127.chain_store()
    try:
        assert where(mine) == where(theirs)
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            mine.execute("CREATE TABLE t (x)")
    finally:
        mine.close()
        theirs.close()


def test_licence_is_item_122s_wording():
    import inspect

    assert f'"licence": "{common.LICENCE}"' in inspect.getsource(i122)
