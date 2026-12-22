"""Earnings' trade-analysis report over made-up ledgers: one scope per managed arm inside the window,
core's money unchanged, credit floors only for credit arms, the declared hypotheses read forward-test."""

import argparse
import hashlib
import json
import sqlite3
from datetime import datetime, timedelta

import pytest
from cherrypick.core import tradereport as core_tr

from cherrypick.earnings import db_paper, paths, scanner, trade_report, verdict

CONDOR = "strat_test:iron_condor"
FLY_DEBIT = "strat_test:expected_move_butterfly"


@pytest.fixture
def book(tmp_path, monkeypatch):
    path = tmp_path / "paper_trades.db"
    monkeypatch.setattr(db_paper, "DB_PATH", path)
    db_paper.cmd_init_db(argparse.Namespace())
    return path


def _ts(day, hhmm="15:40"):
    return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=verdict.ET).timestamp()


def _trade(book, oid, arm, day, pnl, *, credit=1.0, risk=1000.0, reason="profit_target", ctx=None,
           symbol="AAA", entry_cost=1.0, exit_cost=2.0, strategy=None):  # fmt: skip
    conn = sqlite3.connect(book)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(trades)")]
    close = (datetime.fromisoformat(day) + timedelta(days=1)).date().isoformat()
    row = {
        "order_id": oid,
        "strategy": strategy or trade_report.strategy_of(arm),
        "symbol": symbol,
        "expiration": "2027-01-15",
        "legs_json": "[]",
        "entry_credit": credit,
        "arm": arm,
        "quantity": 1,
        "capital_at_risk": risk,
        "entry_cost": entry_cost,
        "exit_cost": exit_cost,
        "entry_slippage": 0.5,
        "exit_slippage": 0.5,
        "opened_at": _ts(day),
        "closed_at": _ts(close, "10:00"),
        "status": "closed",
        "pnl": pnl,
        "exit_reason": reason,
        "entry_context": json.dumps(ctx or {}),
    }
    row = {k: v for k, v in row.items() if k in cols}
    conn.execute(
        f"INSERT INTO trades ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values())
    )
    conn.commit()
    conn.close()


def _review(book, day, symbol, timing, assumed=False):
    conn = sqlite3.connect(book)
    conn.execute(
        "INSERT INTO entry_reviews (scan_date, symbol, timing, timing_assumed, arm) VALUES (?, ?, ?, ?, ?)",
        (day, symbol, timing, int(assumed), "strat_test"),
    )
    conn.commit()
    conn.close()


def _doc(book):
    conn = sqlite3.connect(f"file:{book}?mode=ro", uri=True)
    try:
        return trade_report.build(conn)
    finally:
        conn.close()


def _scope(doc, arm):
    return next(s for s in doc["scopes"] if s["scope"]["name"] == arm)


def test_write_puts_one_paper_file_in_the_data_home(book, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    _trade(book, "a", CONDOR, "2026-11-10", 50.0)
    assert trade_report.main(["--write", "--db", str(book)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["mode"] == "paper" and out["scopes"] == 1
    assert out["written"] == str(tmp_path / "trade_report-paper.json")
    assert json.loads((tmp_path / "trade_report-paper.json").read_text(encoding="utf-8"))["mode"] == "paper"
    with pytest.raises(SystemExit):
        trade_report.main(["--live"])


def test_a_missing_ledger_is_skipped_and_not_created(tmp_path, book, capsys):
    missing = tmp_path / "none.db"
    assert trade_report.main(["--db", str(missing)]) == 0
    assert "skipped" in json.loads(capsys.readouterr().out)
    assert not missing.exists()
    _trade(book, "a", CONDOR, "2026-11-10", 50.0)
    before = hashlib.sha256(book.read_bytes()).hexdigest()
    _doc(book)
    assert hashlib.sha256(book.read_bytes()).hexdigest() == before


def test_one_scope_per_arm_and_no_pooled_scope(book):
    _trade(book, "a", CONDOR, "2026-11-10", 50.0)
    _trade(book, "b", "strat_test:iron_fly", "2026-11-10", -20.0)
    doc = _doc(book)
    assert doc["mode"] == "paper"
    names = [s["scope"]["name"] for s in doc["scopes"]]
    assert names == sorted(names) == ["strat_test:iron_condor", "strat_test:iron_fly"]
    for s in doc["scopes"]:
        assert s["scope"]["mode"] == "paper" and s["scope"]["arm"] == s["scope"]["name"]
        assert len(s["trades_sorted"]) == 1
    assert "arms" not in names


def test_scopes_are_managed_arms_inside_the_window(book):
    _trade(book, "in", CONDOR, "2026-11-06", 10.0)
    _trade(book, "early", CONDOR, "2026-11-05", 999.0)
    _trade(book, "adv", "advised:iron_condor", "2026-11-10", 10.0)
    doc = _doc(book)
    assert [s["scope"]["name"] for s in doc["scopes"]] == [CONDOR]
    scope = _scope(doc, CONDOR)
    assert scope["scope"]["start"] == "2026-11-06"
    assert scope["headline"]["trades"] == 1


def test_same_ledger_gives_identical_document(book):
    for i in range(3):
        _trade(book, f"t{i}", CONDOR, f"2026-11-1{i}", 10.0 * i - 5)
    assert core_tr.dumps(_doc(book)) == core_tr.dumps(_doc(book))
    assert _doc(book)["as_of"] == "2026-11-13"


def test_records_carry_core_money_label_outcome_and_features(book):
    from cherrypick.core import ledgers

    ctx = {
        "iv_rv_ratio": 1.2,
        "dispersion": 0.05,
        "implied_vs_avg_actual": 1.1,
        "expected_move_method": "event_variance",
    }
    _trade(book, "a", CONDOR, "2026-11-10", 50.0, ctx=ctx, reason="profit_target")
    conn = sqlite3.connect(f"file:{book}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    core = ledgers.READERS["earnings"](conn, None, None)[0]
    rec = trade_report.records(conn)[0]
    conn.close()
    for k in ("net_pnl", "gross_pnl", "slippage", "session", "entry_session", "capital"):
        assert rec[k] == core[k]
    assert rec["label"] == "AAA 11-10" and rec["outcome"] == "profit_target"
    assert rec["features"]["iv_rv_ratio"] == 1.2 and rec["features"]["capital_at_risk"] == 1000.0


def test_credit_arms_floor_at_one_times_credit_and_debit_arms_read_nr(book):
    _trade(book, "c", CONDOR, "2026-11-10", -300.0, credit=1.5)
    _trade(book, "d", FLY_DEBIT, "2026-11-10", -80.0, credit=-0.9)
    conn = sqlite3.connect(f"file:{book}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    recs = {r["position_id"]: r for r in trade_report.records(conn)}
    conn.close()
    assert recs["c"]["entry_credit"] == 150.0
    assert recs["d"]["entry_credit"] is None
    assert trade_report.spec_for(CONDOR)["counterfactual_multiple"] == 1.0
    debit = trade_report.spec_for(FLY_DEBIT)
    assert debit["counterfactual_multiple"] is None
    assert any("debit" in n for n in debit["footnote"])


def test_history_rows_add_up(book):
    _trade(book, "c", CONDOR, "2026-11-10", 40.0, credit=1.5)
    _trade(book, "d", FLY_DEBIT, "2026-11-10", 25.0, credit=-0.9)
    doc = _doc(book)
    for arm in (CONDOR, FLY_DEBIT):
        (h,) = _scope(doc, arm)["history"]
        costs = sum((h.get(k) or 0) for k in ("fees", "settlement", "slippage"))
        assert h["gross"] - costs == pytest.approx(h["net"], abs=0.01)
        if arm == CONDOR:
            assert h["entry"] + h["exit"] == pytest.approx(h["gross"], abs=0.01)
        else:
            assert h["entry"] is None and h["exit"] is None


def test_features_from_ledger_rows(book):
    _trade(book, "a", CONDOR, "2026-11-10", 5.0, symbol="AAA", ctx={"dispersion": 0.15})
    _trade(book, "b", CONDOR, "2026-11-10", 5.0, symbol="BBB")
    _trade(book, "c", CONDOR, "2026-11-10", 5.0, symbol="CCC")
    _review(book, "2026-11-10", "AAA", scanner.TIMING_BMO)
    _review(book, "2026-11-10", "BBB", scanner.TIMING_AMC, assumed=True)
    conn = sqlite3.connect(f"file:{book}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    feats = {r["symbol"]: r["features"] for r in trade_report.records(conn)}
    conn.close()
    assert feats["AAA"]["timing"] == "before open" and feats["AAA"]["dispersion"] == 0.15
    assert feats["BBB"]["timing"] == "after close (assumed)"
    assert feats["CCC"]["timing"] is None and feats["CCC"]["dispersion"] is None
    names = [b["name"] for b in trade_report.spec_for(CONDOR)["bands"]]
    assert "Weekday" not in names and names[-1] == "Ending"


def test_ending_is_an_outcome_band_from_the_scope_own_reasons(book):
    _trade(book, "a", CONDOR, "2026-11-10", 5.0, reason="profit_target")
    _trade(book, "b", CONDOR, "2026-11-11", -5.0, reason="post_earnings")
    for i in range(48):
        _trade(book, f"f{i}", CONDOR, "2026-11-12", 1.0, reason="profit_target", symbol=f"F{i}")
    tables = _scope(_doc(book), CONDOR)["bands"]["tables"]
    ending = next(t for t in tables if t["name"] == "Ending")
    assert {r["bucket"] for r in ending["rows"]} == {"profit_target", "post_earnings"}


def _many(book, arm, n, ctx, risk):
    for i in range(n):
        day = (datetime(2026, 11, 9) + timedelta(days=i % 30)).date().isoformat()
        _trade(book, f"{arm}-{i}", arm, day, (-1) ** i * 20.0 - 5, ctx=ctx, risk=risk, symbol=f"S{i}")


def test_hypothesis_buckets_read_forward_test(book):
    _many(book, CONDOR, 30, {"dispersion": 0.15}, 3000.0)
    for i in range(30):
        _trade(
            book, f"lo-{i}", CONDOR, "2026-11-20", 30.0, ctx={"dispersion": 0.05}, risk=1000.0, symbol=f"L{i}"
        )
    scope = _scope(_doc(book), CONDOR)
    ideas = scope["avoid"]["rows"] + scope["improve"]["rows"]
    assert ideas, "a 60-trade scope must name candidates"
    for idea in ideas:
        inside = (idea["band"], idea["bucket"]) in {
            ("Move dispersion", "0.1–0.2"), ("Move dispersion", "≥0.2"),
            ("Capital at risk ($)", "<500"), ("Capital at risk ($)", "≥2500"),
        }  # fmt: skip
        assert idea["status"] == ("forward-test" if inside else "not adopted"), idea
    assert any(i["status"] == "forward-test" for i in ideas)


def test_a_thin_arm_withholds_bands_only(book):
    _trade(book, "a", CONDOR, "2026-11-10", 5.0)
    scope = _scope(_doc(book), CONDOR)
    assert scope["bands"].get("withheld") and scope["bands"].get("trades") == 1
    for key in ("headline", "cumulative", "calendar", "trades_sorted", "largest_losses", "history"):
        assert scope[key] is not None
    assert scope["avoid"]["withheld"] and scope["improve"]["withheld"]


def test_text_sections(book):
    _trade(book, "a", "filtered:iron_condor", "2026-12-21", 5.0)
    scope = _scope(_doc(book), "filtered:iron_condor")
    text = " ".join(scope["fill_and_cost"]["text"])
    assert "modelled" in text and "mid" in text and "own column" in text
    assert "Paper" in scope["fill_and_cost"]["caveat"]
    assert any("twin" in r for r in scope["rules"])
