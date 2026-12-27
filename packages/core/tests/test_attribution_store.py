"""core.attribution.store: MEIC's attribution priced once by the nightly job, in budgeted chunks, and
read from the store by the page.

The guards, each broken on purpose while this was written: a record the job has not priced is counted
as not priced yet, never a zero in an arm's totals; a priced condor is not priced again; a pricing
version change, or a condor settled again, prices it again; a stored refusal is tried again on every
run (a session before the quote history never); the budget stops the run and the next one takes up
what is left; the ledger is never written; and the arm totals fail to add up if a row is left out of
them, or if an unrecorded settlement is drawn as zero in the count.
"""

from __future__ import annotations

import argparse
import hashlib
import sqlite3
from itertools import count

import pytest
from test_attribution import DAY, _files

from cherrypick.core import attribution as A
from cherrypick.core import excursions
from cherrypick.core.attribution import __main__ as cli
from cherrypick.core.attribution import store

KEYS = (*A.FACTORS, "residual")


def _price(tmp_path, db, history, **kw):
    return cli.cmd_price(
        argparse.Namespace(
            db=[db],
            schema="meic_ic",
            store=str(tmp_path / "store.db"),
            history_db=history,
            budget_seconds=kw.pop("budget_seconds", 0),
        )
    )["ledgers"][0]


def _list(tmp_path, db, **kw):
    ns = dict(schema="meic_ic", start=None, end=None, era=None, arm=None, symbol=None, limit=store.ROWS_LIMIT)
    return cli.cmd_list(argparse.Namespace(db=db, store=str(tmp_path / "store.db"), **{**ns, **kw}))


def _read(tmp_path, db, history, pid, steps=False, schema="meic_ic"):
    return cli.cmd_read(
        argparse.Namespace(
            db=db,
            schema=schema,
            position_id=pid,
            steps=steps,
            store=str(tmp_path / "store.db"),
            history_db=history,
        )
    )


def _edit(db, sql, *params):
    w = sqlite3.connect(db)
    with w:
        w.execute(sql, params)
    w.close()


def test_price_then_list_adds_each_arm_to_the_cent_and_counts_what_it_could_not_read(tmp_path):
    db, history = _files(tmp_path)
    got = _price(tmp_path, db, history)
    assert (got["records"], got["priced"], got["refused"], got["kept"], got["remaining"]) == (3, 2, 1, 0, 0)
    out = _list(tmp_path, db)
    assert out["ok"] and set(out["arms"]) == {"control", "wide"}
    # c3 records no fees: counted under its reason, in no arm's money, so no arm row is a partial sum.
    assert out["not_read"] == {"the ledger records no gross, fees or net for the trade": 1}
    assert out["not_priced_yet"] == 0 and len(out["rows"]) == out["rows_total"] == 2
    for arm in (*out["arms"].values(), out["total"]):
        assert round(sum(arm[k] for k in KEYS), 1) == pytest.approx(
            arm["marked"], abs=0.05 * arm["trades"] + 0.02
        )
        assert round(arm["marked"] + arm["unmarked"], 2) == arm["gross"]
        assert round(arm["gross"] - arm["fees"] - arm["settlement"], 2) == arm["net"]
    assert out["arms"]["wide"]["settlement_not_recorded"] == 1 and out["total"]["trades"] == 2
    assert out["total"]["gross"] == round(sum(r["gross"] for r in out["rows"]), 2)
    assert out["total"]["slippage_in_gross"] == round(sum(r["slippage_in_gross"] for r in out["rows"]), 2) > 0
    assert out["overnight_fraction"] == A.OVERNIGHT_FRACTION and out["reasons"] == A.RESIDUAL_REASONS


def test_a_record_the_job_has_not_priced_is_counted_not_drawn_as_zero(tmp_path):
    db, history = _files(tmp_path)
    _price(tmp_path, db, history)
    _edit(
        db,
        "INSERT INTO ic_trades SELECT 'c4', trade_date, symbol, entry_time, exit_time, wing_width, "
        "dollar_multiplier, quantity, put_strike, call_strike, 'control', pnl, fees, settlement_fees, "
        "slippage_dollars, exit_reason FROM ic_trades WHERE ic_order_id = 'c1'",
    )
    out = _list(tmp_path, db)
    assert out["not_priced_yet"] == 1 and out["arms"]["control"]["not_priced_yet"] == 1
    assert out["arms"]["control"]["trades"] == 1 and out["total"]["trades"] == 2


def test_with_no_store_every_record_is_not_priced_yet(tmp_path):
    db, _ = _files(tmp_path)
    out = _list(tmp_path, db)
    assert out["not_priced_yet"] == 3 and out["rows"] == [] and out["stored"]["priced_at"] is None


def test_a_priced_condor_is_not_priced_again(tmp_path, monkeypatch):
    db, history = _files(tmp_path)
    _price(tmp_path, db, history)
    calls = []
    real = store.meic.priced
    monkeypatch.setattr(store.meic, "priced", lambda *a: calls.append(a) or real(*a))
    again = _price(tmp_path, db, history)
    assert again["kept"] == 2 and again["priced"] == 0 and len(calls) == 1  # only c3's refusal, retried


def test_the_budget_stops_the_run_and_the_next_one_takes_up_what_is_left(tmp_path):
    db, history = _files(tmp_path)
    ticks = count()
    where = tmp_path / "store.db"
    from cherrypick.core import ledgers

    with ledgers.open_window(db, "meic_ic") as (conn, records):
        first = store.price_ledger(
            conn,
            records,
            db=db,
            store=where,
            history_db=history,
            budget_seconds=1.5,
            clock=lambda: next(ticks),
        )
    assert (first["priced"] + first["refused"], first["remaining"], first["budget_spent"]) == (1, 2, True)
    assert _list(tmp_path, db)["not_priced_yet"] == 2
    second = _price(tmp_path, db, history)
    assert (second["remaining"], second["budget_spent"]) == (0, False)
    assert _list(tmp_path, db)["not_priced_yet"] == 0


def test_never_priced_records_go_before_the_refusals_tried_again(tmp_path):
    db, history = _files(tmp_path)
    _price(tmp_path, db, history)  # c3 is refused and stored
    _edit(db, "UPDATE ic_trades SET pnl = pnl + 1 WHERE ic_order_id = 'c1'")  # c1 is now stale
    ticks = count()
    from cherrypick.core import ledgers

    with ledgers.open_window(db, "meic_ic") as (conn, records):
        run = store.price_ledger(
            conn,
            records,
            db=db,
            store=tmp_path / "store.db",
            history_db=history,
            budget_seconds=1.5,
            clock=lambda: next(ticks),
        )
    # One slot of budget: it went to the stale c1, not to retrying c3's refusal.
    assert (run["priced"], run["refused"], run["remaining"]) == (1, 0, 1)


def _order_of_pricing(tmp_path, db, history, monkeypatch, *, later=None):
    seen = []
    real = store.meic.priced
    monkeypatch.setattr(store.meic, "priced", lambda conn, pid, *a: seen.append(pid) or real(conn, pid, *a))
    from cherrypick.core import ledgers

    with ledgers.open_window(db, "meic_ic") as (conn, records):
        for r in records:  # one condor closed a day later than the others
            r["session"] = "2026-12-04" if r["position_id"] == later else r["session"]
        store.price_ledger(conn, records, db=db, store=tmp_path / "store.db", history_db=history)
    return seen


def test_the_newest_session_is_priced_first(tmp_path, monkeypatch):
    db, history = _files(tmp_path)
    assert _order_of_pricing(tmp_path, db, history, monkeypatch, later="c2")[0] == "c2"


def test_the_refusal_tried_again_longest_ago_goes_first(tmp_path, monkeypatch):
    db, history = _files(tmp_path)
    _edit(db, "UPDATE ic_trades SET call_strike = NULL WHERE ic_order_id = 'c1'")
    _price(tmp_path, db, history)  # c1 and c3 are refused and stored
    w = sqlite3.connect(tmp_path / "store.db")
    with w:
        w.execute("UPDATE attribution SET priced_at = '2000-01-01' WHERE position_id = 'c3'")
    w.close()
    assert _order_of_pricing(tmp_path, db, history, monkeypatch) == ["c3", "c1"]


def test_a_run_stopped_by_an_error_keeps_what_it_priced(tmp_path, monkeypatch):
    db, history = _files(tmp_path)
    real = store.meic.priced

    def dies_on_the_third(conn, pid, *a):
        if pid == "c1":  # the last in the newest-first order
            raise OSError("history locked")
        return real(conn, pid, *a)

    monkeypatch.setattr(store.meic, "priced", dies_on_the_third)
    with pytest.raises(OSError):
        _price(tmp_path, db, history)
    assert _list(tmp_path, db)["not_priced_yet"] == 1


def test_a_pricing_version_change_prices_it_again(tmp_path, monkeypatch):
    db, history = _files(tmp_path)
    _price(tmp_path, db, history)
    monkeypatch.setattr(store, "PRICER_VERSION", store.PRICER_VERSION + 1)
    assert _list(tmp_path, db)["not_priced_yet"] == 3
    assert _price(tmp_path, db, history)["priced"] == 2
    assert _list(tmp_path, db)["not_priced_yet"] == 0


def test_a_condor_settled_again_is_priced_again(tmp_path):
    db, history = _files(tmp_path)
    _price(tmp_path, db, history)
    _edit(db, "UPDATE ic_trades SET fees = 4.0 WHERE ic_order_id = 'c1'")
    assert _list(tmp_path, db)["not_priced_yet"] == 1
    assert _price(tmp_path, db, history)["priced"] == 1
    c1 = {r["position_id"]: r for r in _list(tmp_path, db)["rows"]}["c1"]
    assert c1["fees"] == 3.0 and c1["gross"] - c1["fees"] - c1["settlement"] == 8.5


def test_a_stored_refusal_is_tried_again_every_run_unless_no_run_could_price_it(tmp_path, monkeypatch):
    db, history = _files(tmp_path)
    _edit(db, "UPDATE ic_trades SET trade_date = '2026-10-01' WHERE ic_order_id = 'c2'")
    first = _price(tmp_path, db, history)
    assert first["refused"] == 2  # c2 before the quote history, c3 without fees
    calls = []
    real = store.meic.priced
    monkeypatch.setattr(store.meic, "priced", lambda *a: calls.append(a[1]) or real(*a))
    again = _price(tmp_path, db, history)
    assert calls == ["c3"] and again["kept"] == 2  # c1 priced, c2 permanent; c3 retried
    assert _list(tmp_path, db)["not_read"][excursions.BEFORE_QUOTES] == 1


def test_the_ledger_is_never_written(tmp_path):
    db, history = _files(tmp_path)
    before = hashlib.sha256(open(db, "rb").read()).hexdigest()
    _price(tmp_path, db, history)
    _read(tmp_path, db, history, "c1", steps=True)
    assert hashlib.sha256(open(db, "rb").read()).hexdigest() == before


def test_read_gives_the_stored_row_and_its_steps_on_demand(tmp_path):
    db, history = _files(tmp_path)
    live = _read(tmp_path, db, history, "c1")
    assert live["attributed"] and live["stored"] is False and "steps" not in live  # priced on the read
    _price(tmp_path, db, history)
    row = _read(tmp_path, db, history, "c1")
    assert row["stored"] is True and "steps" not in row
    assert {k: v for k, v in row.items() if k != "stored"} == {k: v for k, v in live.items() if k != "stored"}
    assert round(sum(row[k] for k in KEYS), 2) == row["marked"]
    assert round(row["marked"] + row["unmarked"], 2) == row["gross"]
    assert round(row["gross"] - row["fees"] - row["settlement"], 2) == row["net"]
    assert row["theta_vega"] == round(row["theta"] + row["vega"], 2)
    assert row["first_mark"] < row["last_mark"] and 0 < row["coverage"] <= 1
    assert _read(tmp_path, db, history, "c3", steps=True)["attributed"] is False  # a refusal with --steps
    full = _read(tmp_path, db, history, "c1", steps=True)
    assert full["steps"] and full["stored"] is False  # the store keeps no steps: priced on the read
    assert {k: v for k, v in full.items() if k not in ("steps", "stored")} == {
        k: v for k, v in row.items() if k != "stored"
    }
    for s in full["steps"]:
        assert round(sum(s[k] for k in KEYS), 2) == s["net"]
    assert round(sum(s["net"] for s in full["steps"]), 1) == pytest.approx(
        row["marked"], abs=0.005 * len(full["steps"])
    )
    refused = _read(tmp_path, db, history, "c3")
    assert refused["ok"] and not refused["attributed"] and "no gross, fees or net" in refused["reason"]
    assert not _read(tmp_path, db, history, "nope")["ok"]


def test_each_arm_counts_its_sessions_thin_coverage_unpriced_steps_and_unread_trades(tmp_path, monkeypatch):
    db, history = _files(tmp_path)
    _price(tmp_path, db, history)
    out = _list(tmp_path, db, limit=0)
    assert out["rows"] == [] and out["rows_total"] == 2  # the totals do not wait on the rows
    assert out["total"]["sessions"] == 1 and out["arms"]["wide"]["sessions"] == 1
    assert out["total"]["first_session"] == out["total"]["last_session"] == DAY
    assert out["coverage_floor"] == store.LOW_COVERAGE
    # c3 (control) could not be read: counted under its reason in its own arm, in no other
    reason = "the ledger records no gross, fees or net for the trade"
    assert out["arms"]["control"]["not_read"] == {reason: 1} and out["arms"]["wide"]["not_read"] == {}
    assert out["total"]["not_read"] == out["not_read"]
    rows = _list(tmp_path, db)["rows"]
    assert out["total"]["low_coverage"] == sum(r["coverage"] < store.LOW_COVERAGE for r in rows)
    assert out["total"]["unpriced_leg_steps"] == sum(r["unpriced_leg_steps"] for r in rows)
    monkeypatch.setattr(store, "LOW_COVERAGE", 2.0)  # every trade is thinner than that
    assert _list(tmp_path, db)["total"]["low_coverage"] == 2


def test_a_read_says_when_each_side_left_the_book(tmp_path):
    db, history = _files(tmp_path)
    out = _read(tmp_path, db, history, "c1")
    assert out["coverage_floor"] == store.LOW_COVERAGE and out["reasons"] == A.RESIDUAL_REASONS
    assert out["exits"] == [{"side": "put", "time": "2026-12-03T11:00:00-05:00", "reason": None}]


def test_a_module_that_is_not_read_says_so(tmp_path):
    db, history = _files(tmp_path)
    for out in (
        _list(tmp_path, db, schema="weeklyput"),
        _read(tmp_path, db, history, "x", schema="weeklyput"),
    ):
        assert out["ok"] and out["read"] is False and out["reason"] == store.NOT_READ


def test_list_limits_rows_and_filters_an_arm_but_the_totals_cover_every_arm(tmp_path):
    db, history = _files(tmp_path)
    _price(tmp_path, db, history)
    one = _list(tmp_path, db, limit=1)
    assert len(one["rows"]) == 1 and one["rows_total"] == 2 and one["total"]["trades"] == 2
    wide = _list(tmp_path, db, arm="wide")
    assert [r["arm"] for r in wide["rows"]] == ["wide"] and wide["total"]["trades"] == 2


def test_list_of_one_symbol_leaves_the_others_out_of_the_totals(tmp_path):
    db, history = _files(tmp_path)
    _price(tmp_path, db, history)
    whole = _list(tmp_path, db)
    _edit(db, "UPDATE ic_trades SET symbol = 'XSP' WHERE arm = 'wide'")
    spx = _list(tmp_path, db, symbol="SPX")
    assert "wide" not in spx["arms"] and "wide" in whole["arms"]
    assert spx["total"]["trades"] == whole["total"]["trades"] - 1
    assert _list(tmp_path, db, symbol="QQQ")["total"]["trades"] == 0


def test_a_live_close_is_priced_and_listed_under_the_arm_that_took_it(tmp_path):
    """MEIC's live ledger tags every close `arm = 'live'` (the account) and the arm in `live_arm`: the
    price, list and read commands all name the arm, so an arm page in live mode finds its trades."""
    db, history = _files(tmp_path)
    _edit(db, "ALTER TABLE ic_trades ADD COLUMN live_arm TEXT")
    _edit(db, "UPDATE ic_trades SET live_arm = arm, arm = 'live'")
    _price(tmp_path, db, history)
    out = _list(tmp_path, db, arm="wide")
    assert set(out["arms"]) == {"control", "wide"} and out["not_priced_yet"] == 0
    assert [r["arm"] for r in out["rows"]] == ["wide"]
    pid = out["rows"][0]["position_id"]
    read = _read(tmp_path, db, history, pid)
    assert read["stored"] and read["arm"] == "wide"


def test_a_trade_over_the_bound_is_listed_with_its_cause(tmp_path, monkeypatch):
    db, history = _files(tmp_path)
    monkeypatch.setattr(A, "RESIDUAL_BOUND_FLOOR", -1.0)  # every residual is past it
    monkeypatch.setattr(A, "RESIDUAL_BOUND_FRACTION", -1.0)
    _price(tmp_path, db, history)
    out = _list(tmp_path, db)
    assert out["total"]["over_bound"] == 2 and len(out["over_bound"]) == 2
    assert all(o["cause"]["reason"] in A.RESIDUAL_REASONS for o in out["over_bound"])
    assert _read(tmp_path, db, history, "c1")["over_bound_cause"]["reason"] in A.RESIDUAL_REASONS


def test_a_ledger_that_is_not_there_is_skipped_not_a_failure(tmp_path):
    out = cli.cmd_price(
        argparse.Namespace(
            db=[str(tmp_path / "none.db")],
            schema="meic_ic",
            store=str(tmp_path / "s.db"),
            history_db=None,
            budget_seconds=0,
        )
    )
    assert out["ok"] and out["ledgers"][0]["skipped"]


#: `store.pricer_digest()` per pricing version, computed under CI's Python (3.13): `ast.dump` differs
#: between Python versions. A change to the pricing code fails this test: bump `store.PRICER_VERSION`
#: (the store then prices every position again) and add the new digest under it.
PRICER_DIGEST = {
    1: "56e2a45dd8f065b59f67d862aede953cbc1d0b8dd5376254474328bde678cab8",
}


def test_the_pricing_is_pinned_to_its_version():
    got = store.pricer_digest()
    assert store.PRICER_VERSION == max(PRICER_DIGEST), "add this version's digest to PRICER_DIGEST"
    assert got == PRICER_DIGEST[store.PRICER_VERSION], (
        f"the pricing code changed ({got}): bump store.PRICER_VERSION and pin the new digest"
    )
