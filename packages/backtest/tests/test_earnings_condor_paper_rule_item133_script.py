"""Item 133's script (earnings_condor_paper_rule_item133.py): invented chains, bars and trades only;
the stores, Dolt and the paper ledger are never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
import test_earnings_condor_gates_item132_script as t132
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest import chainfetch
from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "earnings_condor_paper_rule_item133",
    Path(__file__).resolve().parents[1] / "scripts" / "earnings_condor_paper_rule_item133.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)
e31 = m.item31


@pytest.fixture(autouse=True)
def _no_paper_ledger(monkeypatch):
    # The result reads the paper ledger under the home folder; a test never does.
    monkeypatch.setattr(m, "paper_trades", lambda: [])


_row = t132._row


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [_row(f"2024-01-{d:02d}") for d in range(2, 9)]
    m.LAST["rows"] = rows
    doc = json.loads(json.dumps(m.result_doc({m.ARM: rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_is_item_132s():
    assert [s["step"] for s in m.CHAIN] == [
        "plan", "oi-plan", "fetch-oi", "fetch-sample", "smoke", "fetch-chains", "study"
    ]  # fmt: skip


# --------------------------------------------------------------------------- the agreement


def _paper(*keys):
    return [{"symbol": s, "date": d, "net": 1.0} for s, d in keys]


def test_the_agreement_counts_paper_trades_admitted_and_own_picks_paper_skipped():
    rows = [
        _row("2026-08-03", "A"),
        _row("2026-08-04", "B"),
        _row("2026-08-05", "C", fails=["option_volume"]),
        _row("2026-08-06", "D"),
        _row("2026-06-01", "E"),
    ]
    paper = _paper(("A", "2026-08-03"), ("B", "2026-08-04"), ("C", "2026-08-05"), ("F", "2026-08-07"),
                   ("G", "2026-12-08"))  # fmt: skip
    got = m.agreement(rows, paper, {("F", "2026-08-07"): "rejected: bid_ask_spread_too_wide"})
    assert got["paper"] == 4, "a paper trade after the window is left out"
    assert (got["paper_admitted"], got["admitted"]) == (2, 3)
    assert got["admitted_share"] == 0.5 and got["skipped_share"] == pytest.approx(1 / 3)
    assert not got["holds"]
    assert {x["symbol"]: x["why"] for x in got["missed"]} == {
        "C": "gates: option_volume", "F": "rejected: bid_ask_spread_too_wide"
    }  # fmt: skip


def test_the_agreement_holds_at_its_bars():
    rows = [_row(f"2026-08-{d:02d}", s) for d, s in zip(range(3, 13), "ABCDEFGHIJ", strict=True)]
    paper = _paper(*[(s, f"2026-08-{d:02d}") for d, s in zip(range(3, 11), "ABCDEFGH", strict=True)])
    got = m.agreement(rows, paper, {})
    assert got["admitted_share"] == 1.0 and got["skipped_share"] == 0.2 and got["holds"]
    got = m.agreement(rows, paper[:7] + _paper(("Z", "2026-08-20")), {})
    assert got["admitted_share"] == 7 / 8 and got["skipped_share"] == 0.3 and not got["holds"]
    short = m.agreement(rows[:7], paper[:7] + _paper(("X", "2026-08-21"), ("Y", "2026-08-22")), {})
    assert short["admitted_share"] == 7 / 9 and short["skipped_share"] == 0.0 and not short["holds"]


def test_an_arm_whose_replay_does_not_pick_papers_trades_is_no_verdict(monkeypatch):
    rows = [_row(f"2026-08-{d:02d}", "A") for d in range(3, 9)]
    monkeypatch.setattr(m.common, "result_doc", lambda item, rule, arms, rep: {
        "verdict": {m.ARM: "pass"}, "arms": {m.ARM: {"verdict": "pass", "why": "passed"}}})  # fmt: skip
    monkeypatch.setattr(m, "paper_trades", lambda: _paper(("Q", "2026-08-03")))
    m.LAST["rows"] = rows
    doc = m.result_doc({m.ARM: rows})
    assert doc["verdict"][m.ARM] == "no verdict" and "paper's" in doc["arms"][m.ARM]["why"]
    assert "\n" not in doc["arms"][m.ARM]["why"]


# --------------------------------------------------------------------------- the replay


SYM, ENTRY = t132.SYM, t132.ENTRY


def _world(tmp_path, monkeypatch, *, others=0, spread=0.04):
    """Item 132's invented event on TST, its entry quotes `spread` wide (a share of mid at least)."""
    pytest.importorskip("cherrypick.earnings.management")
    front = e31.front_expiry(ENTRY, "after_close", ENTRY)
    back = e31.back_expiry(front, e31.weekly_candidates(ENTRY))
    db = tmp_path / "eod_chains.db"
    conn = sqlite3.connect(db)
    conn.executescript(chainfetch.SCHEMA)

    def rows(spot, years, vol, wide):
        out = []
        for r in t132._chain_rows(spot, years, vol):
            mid = (r["bid"] + r["ask"]) / 2
            half = max(wide * mid, 0.02)
            out.append({**r, "bid": max(0.0, mid - half), "ask": mid + half})
        return out

    lay = [(ENTRY, front, 1.0, spread), (ENTRY, back, 0.5, spread)]
    lay += [(s, front, 0.4, 0.02) for s in e31.sessions_between(e31.cal.next_trading_day(ENTRY), front)]
    for session, exp, vol, wide in lay:
        years = max((exp - session).days, 1) / 365.0
        key = (SYM, session.isoformat(), exp.isoformat())
        chainfetch.write_chain(conn, key, rows(100.0, years, vol, wide))
        for i in range(others):
            other = exp + timedelta(days=35 + 7 * i)
            chainfetch.write_chain(conn, (SYM, session.isoformat(), other.isoformat()),
                                   t132._chain_rows(100.0, (other - session).days / 365.0, 0.5))  # fmt: skip
    conn.commit()
    conn.close()
    oi_db = tmp_path / "open_interest.db"
    t132._oi_store([(SYM, ENTRY.isoformat(), front.isoformat(), "C", 100.0, 5000)],
                   [(SYM, ENTRY.isoformat(), "complete")], str(oi_db)).close()  # fmt: skip
    ev = {**e31.event_row(SYM, ENTRY, "after_close"), "expiration": front.isoformat()}
    data = e31.MarketData(t132._bars(ENTRY - timedelta(days=130), front + timedelta(days=40)),
                          {SYM: [(ENTRY - timedelta(days=i), 1.0, 1.5) for i in range(1, 8)]})  # fmt: skip
    monkeypatch.setattr(m, "events", lambda: [ev])
    monkeypatch.setattr(m.item132, "market_data", lambda names, rep=None: data)
    monkeypatch.setattr(m.item132, "all_reports", lambda names: {})
    monkeypatch.setattr(m.item132, "oi_db", lambda: oi_db)
    monkeypatch.setattr(m.common, "rate_reader", lambda years: lambda d: 0.0)

    class Inputs:
        smoke = False

    return Inputs(), db


def _run(inputs, db):
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item133-replay") as rep:
            return m.trades(inputs, conn, rep)
    finally:
        conn.close()


def test_an_entry_item_31s_spread_test_refuses_is_traded_under_papers_screen(tmp_path, monkeypatch):
    # A 10% at-the-money spread: over item 31's 7.5%, under the module's 15%.
    inputs, db = _world(tmp_path, monkeypatch, spread=0.05)
    arms = _run(inputs, db)
    assert len(arms[m.ARM]) == 1, m.SKIPS
    conn = sqlite3.connect(db)
    try:
        study = e31.Study(m.item132.market_data([SYM]), e31.Chains(conn), e31.study_config(), {})
        rec = study.trade("iron_condor", m.events()[0], "event")
    finally:
        conn.close()
    assert "pit_spread" in rec["reject"], "item 31's own study refuses the same entry"


def test_an_event_not_traded_carries_its_reason(tmp_path, monkeypatch):
    inputs, db = _world(tmp_path, monkeypatch, spread=0.20)  # 40% wide: over the module's 15%
    arms = _run(inputs, db)
    assert arms[m.ARM] == []
    assert "bid_ask_spread_too_wide" in m.OUTCOMES[(SYM, ENTRY.isoformat())]


def _small_store(tmp_path, monkeypatch):
    """Many rows under few sessions (twelve other expiries on each), so a scan of the store costs far
    more than a seek."""
    return _world(tmp_path, monkeypatch, others=12)


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item133-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_window_is_item_132s():
    assert m.PAPER_WINDOW == ("2026-07-15", "2026-12-04") and date.fromisoformat(m.PAPER_WINDOW[1])
