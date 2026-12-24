"""The filtered arm (#2110): the season review's entry filters as a paper arm beside the control.

The rule is the declared hypotheses run on the stored row; the arm opens a twin of each control entry
they keep, from its start session, and leaves the control exactly as it would be without the arm."""

import argparse
import datetime as dt
import json
import sqlite3
import types

import pytest

from cherrypick.earnings import (
    db_paper,
    entry_hypotheses,
    exit_arm,
    filtered_arm,
    paper_loop,
    rank_strategies,
    scanner,
    universe,
)
from cherrypick.earnings import strat_test_harness as r
from cherrypick.earnings import strategy_metrics as metrics

CTX_SKIP = {"dispersion": 0.12, "iv_rv_ratio": 1.5, "implied_vs_avg_actual": 1.0}
CTX_KEEP = {"dispersion": 0.05, "iv_rv_ratio": 1.5, "implied_vs_avg_actual": 1.0}
CTX_CHEAP = {"dispersion": 0.05, "iv_rv_ratio": 1.2, "implied_vs_avg_actual": 0.8}


@pytest.fixture
def book(tmp_path, monkeypatch):
    path = tmp_path / "paper_trades.db"
    monkeypatch.setattr(db_paper, "DB_PATH", path)
    monkeypatch.setattr(metrics, "DB_PATH", path)
    monkeypatch.setattr(metrics, "PAPER_DB_PATH", path)
    db_paper.cmd_init_db(argparse.Namespace())
    return path


# --------------------------------------------------------------------------- the rule
@pytest.mark.parametrize(
    ("strategy", "ctx", "names"),
    [
        ("iron_condor", CTX_SKIP, ["dispersion_ge_0.10"]),
        ("iron_fly", CTX_SKIP, ["dispersion_ge_0.10"]),
        ("iron_condor", CTX_CHEAP, ["cheap_options"]),
        ("iron_fly", CTX_CHEAP, []),  # cheap options is not the fly's filter
        ("iron_condor", CTX_KEEP, []),
        ("iron_condor", {}, []),  # a missing covariate enters
    ],
)
def test_the_rule_is_the_declared_hypotheses(strategy, ctx, names):
    assert filtered_arm.skips(strategy, {"entry_context": ctx, "capital_at_risk": 800.0}) == names
    assert filtered_arm.skips(strategy, {"entry_context": json.dumps(ctx), "capital_at_risk": 800.0}) == names


def test_a_missing_covariate_reads_unscored_and_still_does_not_skip():
    row = {"entry_context": {"dispersion": 0.12, "iv_rv_ratio": 1.5}}
    assert filtered_arm.rule_reads("iron_condor", row) == {"dispersion_ge_0.10": True, "cheap_options": None}
    assert filtered_arm.skips("iron_condor", row) == ["dispersion_ge_0.10"]
    kept = {"entry_context": CTX_KEEP}
    assert filtered_arm.rule_reads("iron_condor", kept) == {
        "dispersion_ge_0.10": False,
        "cheap_options": False,
    }


def test_the_rules_name_only_declared_hypotheses_for_their_strategy():
    declared = {h.name: h.strategies for h in entry_hypotheses.HYPOTHESES}
    for strategy, names in filtered_arm.RULES.items():
        assert all(strategy in declared[n] for n in names)


def test_the_decision_at_entry_equals_the_predicates_on_the_stored_row(book):
    """The save spec carries `entry_context` as a dict; the ledger stores JSON. Both read the same."""
    spec = {
        "order_id": "c1",
        "strategy": "iron_condor",
        "symbol": "AAA",
        "expiration": "2026-12-24",
        "legs_json": "[]",
        "entry_credit": 1.0,
        "arm": "strat_test:iron_condor",
        "quantity": 1,
        "capital_at_risk": 800.0,
        "entry_context": CTX_SKIP,
    }
    db_paper.cmd_save_trade(argparse.Namespace(data=json.dumps(spec)))
    conn = sqlite3.connect(book)
    conn.row_factory = sqlite3.Row
    stored = dict(conn.execute("SELECT * FROM trades WHERE order_id = 'c1'").fetchone())
    conn.close()
    from_stored = [
        h.name
        for h in entry_hypotheses.HYPOTHESES
        if h.name in filtered_arm.RULES["iron_condor"] and h.skips(stored)
    ]
    assert filtered_arm.skips("iron_condor", spec) == from_stored == ["dispersion_ge_0.10"]


def test_the_tag_and_its_test():
    assert filtered_arm.tag("iron_fly") == "filtered:iron_fly"
    assert filtered_arm.is_arm("filtered:iron_condor") and filtered_arm.is_arm("filtered:iron_fly")
    assert not filtered_arm.is_arm("filtered:calendar")
    assert not filtered_arm.is_arm("strat_test:iron_fly") and not filtered_arm.is_arm(None)


def test_the_arm_runs_from_its_start_and_for_its_strategies_only():
    assert not filtered_arm.applies("iron_fly", "2026-12-18")
    assert filtered_arm.applies("iron_fly", filtered_arm.START)
    assert not filtered_arm.applies("calendar", filtered_arm.START)


# --------------------------------------------------------------------------- opening
_CAL = [{"symbol": "AAA", "date": "2026-12-22", "timing": "After market close"}]


def _drive(monkeypatch, today, strategy, ctx, saves, rows, save_ok=lambda spec: True):
    monkeypatch.setattr(scanner, "et_today", lambda: today)
    monkeypatch.setattr(rank_strategies, "_ensure_dolt_running", lambda: True)
    monkeypatch.setattr(rank_strategies, "_verify_tastytrade_connection", lambda: True)
    monkeypatch.setattr(r, "_capture_market_context", lambda day: None)
    monkeypatch.setattr(r, "_save_entry_review", lambda *a, **k: rows.append(("review", a)))
    monkeypatch.setattr(
        scanner,
        "_load_config",
        lambda *a, **k: {"strategies": {name: {} for name in rank_strategies._REGISTRY_BY_NAME}},
    )
    monkeypatch.setattr(scanner, "fetch_entry_window_calendar", lambda config, **k: list(_CAL))
    monkeypatch.setattr(
        r,
        "_scan_stream",
        lambda *a, **k: [
            (
                _CAL[0],
                [
                    {
                        "name": strategy,
                        "reject_reasons": [],
                        "accepted": True,
                        "criteria": {},
                        "composite_score": 1.0,
                    }
                ],
                None,
            )
        ],
    )
    monkeypatch.setattr(r, "_log_scan_row", lambda *a, **kw: rows.append((a, kw)))
    monkeypatch.setattr(r, "_past_entry_window", lambda config: False)
    monkeypatch.setattr(universe, "refusal", lambda *a: None)
    monkeypatch.setattr(universe, "load", lambda path=None: {"updated_on": None})
    legs = [{"symbol": "AAA  261224C00100000", "action": "Sell to Open", "quantity": 1}]
    monkeypatch.setitem(
        r._ORDER_FNS,
        strategy,
        lambda *a: {
            "ok": True,
            "order": {"legs": legs},
            "expiration": "2026-12-24",
            "underlying_price": 100.0,
        },
    )
    monkeypatch.setattr(
        r.sizing, "compute_position_size", lambda *a: {"ok": True, "quantity": 1, "capital_at_risk": 800.0}
    )
    monkeypatch.setattr(r, "_leg_quotes_for_symbols", lambda *a: {legs[0]["symbol"]: {"bid": 1, "ask": 1.2}})
    monkeypatch.setattr(r.costs, "apply_entry_costs", lambda *a: {"total_cost": 1.0, "slippage": 0.1})
    monkeypatch.setattr(r, "_avg_sold_iv", lambda *a: 0.5)
    monkeypatch.setattr(r.scanner, "with_entry_quotes", lambda legs_, *a: legs_)
    monkeypatch.setattr(r, "_with_streamer_symbols", lambda legs_, q: legs_)
    monkeypatch.setattr(r, "_per_contract_credit", lambda order: 1.0)
    monkeypatch.setattr(r, "_entry_context", lambda criteria, score: dict(ctx))
    monkeypatch.setattr(r, "_register_open_legs", lambda order_id, legs: rows.append(("legs", order_id)))
    monkeypatch.setattr(r.time, "time", lambda: 1.0)

    def save(ns):
        spec = json.loads(ns.data)
        saves.append(spec)
        return {"ok": True} if save_ok(spec) else {"ok": False, "error": "boom"}

    monkeypatch.setattr(r.db_paper, "cmd_save_trade", save)
    return r.cmd_run_entries(types.SimpleNamespace(date=None))


def _control(rows):
    return [
        x
        for x in rows
        if not (isinstance(x[0], tuple) and len(x[0]) > 3 and str(x[0][3]).startswith("filtered:"))
    ]


def test_a_kept_entry_opens_one_twin_after_the_control(monkeypatch):
    saves, rows = [], []
    out = _drive(monkeypatch, dt.date(2026, 12, 21), "iron_fly", CTX_KEEP, saves, rows)
    control, twin = saves
    assert twin == {**control, "order_id": f"filtered-{control['order_id']}", "arm": "filtered:iron_fly"}
    assert ("legs", twin["order_id"]) in rows
    assert out["filtered"] == [
        {"symbol": "AAA", "strategy": "iron_fly", "opened": True, "order_id": twin["order_id"]}
    ]
    assert [s["order_id"] for s in out["opened"]] == [control["order_id"]]


def test_a_skipped_entry_is_an_execution_drop_under_the_arm(monkeypatch):
    monkeypatch.setattr(exit_arm, "START", "2099-01-01")  # the exit arm's own twin is test_exit_arm's
    saves, rows = [], []
    out = _drive(monkeypatch, dt.date(2026, 12, 21), "iron_condor", CTX_SKIP, saves, rows)
    assert len(saves) == 1
    drops = [kw for a, kw in rows if isinstance(a, tuple) and len(a) > 3 and a[3] == "filtered:iron_condor"]
    assert drops == [
        {"stage": "execution", "outcome": "dropped", "reason": "filter_skip: dispersion_ge_0.10"}
    ]
    assert out["filtered"][0]["opened"] is False


@pytest.mark.parametrize("ctx", [CTX_KEEP, CTX_SKIP])
def test_the_control_is_identical_with_the_arm_on_or_off(monkeypatch, ctx):
    monkeypatch.setattr(exit_arm, "START", "2099-01-01")  # the exit arm's own twin is test_exit_arm's
    on_saves, on_rows = [], []
    on = _drive(monkeypatch, dt.date(2026, 12, 21), "iron_condor", ctx, on_saves, on_rows)
    monkeypatch.setattr(filtered_arm, "START", "2099-01-01")
    off_saves, off_rows = [], []
    off = _drive(monkeypatch, dt.date(2026, 12, 21), "iron_condor", ctx, off_saves, off_rows)
    assert on_saves[0] == off_saves[0] and len(off_saves) == 1
    assert [x for x in _control(on_rows) if x[0] != "legs" or not x[1].startswith("filtered-")] == off_rows
    assert {k: v for k, v in on.items() if k != "filtered"} == {
        k: v for k, v in off.items() if k != "filtered"
    }
    assert off["filtered"] == []


def test_nothing_opens_before_the_start_or_for_another_strategy(monkeypatch):
    saves = []
    _drive(monkeypatch, dt.date(2026, 12, 18), "iron_fly", CTX_KEEP, saves, [])
    assert len(saves) == 1
    other = next(
        n for n in r._ORDER_FNS if n not in filtered_arm.RULES and not r.strategy_retired(n, "2026-12-21")
    )
    saves = []
    _drive(monkeypatch, dt.date(2026, 12, 21), other, CTX_KEEP, saves, [])
    assert len(saves) == 1


def test_a_dropped_control_opens_no_twin(monkeypatch):
    saves, rows = [], []
    out = _drive(
        monkeypatch, dt.date(2026, 12, 21), "iron_fly", CTX_KEEP, saves, rows, save_ok=lambda s: False
    )
    assert len(saves) == 1 and out["filtered"] == []


def test_a_failed_twin_save_is_a_drop_and_never_fails_the_control(monkeypatch):
    saves, rows = [], []
    out = _drive(
        monkeypatch,
        dt.date(2026, 12, 21),
        "iron_fly",
        CTX_KEEP,
        saves,
        rows,
        save_ok=lambda s: not s["order_id"].startswith("filtered-"),
    )
    assert len(out["opened"]) == 1 and out["skipped"] == []
    assert out["filtered"][0]["reason"] == "save_trade_failed: boom"


# --------------------------------------------------------------------------- managing and reading
def test_the_loop_manages_the_arm_and_still_refuses_advised():
    assert paper_loop.managed_book("filtered:iron_fly") is True
    assert paper_loop.managed_book("advised:iron_fly") is False
    assert r._is_managed_book("filtered:iron_condor") and not r._is_managed_book("filtered:calendar")


def test_no_reader_pools_the_arm(book):
    for arm, oid in (("strat_test:iron_fly", "c"), ("filtered:iron_fly", "f")):
        db_paper.cmd_save_trade(
            argparse.Namespace(
                data=json.dumps(
                    {
                        "order_id": oid,
                        "strategy": "iron_fly",
                        "symbol": "AAA",
                        "expiration": "2026-12-24",
                        "legs_json": "[]",
                        "entry_credit": 1.0,
                        "arm": arm,
                        "quantity": 1,
                        "capital_at_risk": 800.0,
                    }
                )
            )
        )
    conn = sqlite3.connect(book)
    frag, params = metrics.book_family_filter("strat_test")
    assert [x for (x,) in conn.execute(f"SELECT order_id FROM trades WHERE {frag}", params)] == ["c"]
    conn.close()
