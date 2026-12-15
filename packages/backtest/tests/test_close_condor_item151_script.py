"""Item 151's script (close_condor_item151.py): an invented store only, the vendor's never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "close_condor_item151", Path(__file__).resolve().parents[1] / "scripts" / "close_condor_item151.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_one_read_on_three_bars():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == [] and "holdout_min_n" not in m.RULE and m.RULE["delta"] is True
    assert m.RULE["tail"]["max_ratio"] == 2.0 and m.RULE["tail"]["seed"] == 151
    assert m.RULE["coverage"] == {"max_skipped_share": 0.05}


def test_the_structure_is_item_58s_condor():
    spec = importlib.util.spec_from_file_location("item58", Path(m.__file__).with_name("close_fly_item58.py"))
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    assert (m.SPEC["entry"], m.SPEC["wing"], m.SPEC["offset"]) == (
        old.ENTRY_TIME,
        old.WING,
        old.CONDOR_OFFSET,
    )
    assert m.SPEC["official"] == old.OFFICIAL
    chain = _chain(5000.4)
    assert m.condor_legs(chain, 5000.4) == old.condor_legs(chain, 5000.4, old.WING)
    legs = m.condor_legs(chain, 5000.4)
    assert m.credit(chain, legs, "model") == old.credit(chain, legs, "working")
    assert m.credit(chain, legs, "mid") == old.credit(chain, legs, "mid")
    assert m.settle(legs, 5013.0) == old.settle(legs, 5013.0)


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


# --------------------------------------------------------------------------- an invented chain
def _chain(spot: float, *, delta: bool = True) -> dict:
    """Strikes every 5 points around `spot`: a put and a call each, a dime wide, with a delta."""
    out = {}
    base = int(spot // 5) * 5
    for k in range(base - 40, base + 45, 5):
        call = max(0.05, round(max(0.0, spot - k) + 1.5 / (1 + abs(k - spot) / 3), 2))
        put = max(0.05, round(max(0.0, k - spot) + 1.5 / (1 + abs(k - spot) / 3), 2))
        dc = max(0.01, min(0.99, 0.5 + (spot - k) / 20))
        out[(float(k), "C")] = {"bid": call, "ask": round(call + 0.1, 2), "delta": dc if delta else None}
        out[(float(k), "P")] = {"bid": put, "ask": round(put + 0.1, 2), "delta": dc - 1 if delta else None}
    return out


def test_the_shorts_sit_a_point_or_more_from_spot_with_ten_point_wings():
    legs = m.condor_legs(_chain(5000.4), 5000.4)
    assert legs == [((5005.0, "C"), -1), ((4995.0, "P"), -1), ((5015.0, "C"), 1), ((4985.0, "P"), 1)]
    assert m.condor_legs({k: v for k, v in _chain(5000.4).items() if k[1] == "C"}, 5000.4) is None


def test_a_session_is_whole_position_dollars_net_of_the_open_and_settlement_fees():
    chain = _chain(5000.4)
    inside = m.session_row("2024-03-01", (5000.4, chain), 5001.0, 0.05, "model")
    assert inside["itm"] == 0 and inside["net"] == round(inside["credit"] - inside["cost"], 2)
    assert inside["bp"] == round(m.SPEC["wing"] * 100 - inside["credit"], 2) and inside["days"] == 1
    through = m.session_row("2024-03-01", (5000.4, chain), 5030.0, 0.05, "model")
    assert through["itm"] == 2 and through["cost"] > inside["cost"]
    assert through["net"] == round(inside["credit"] - 1000.0 - through["cost"], 2)
    mid = m.session_row("2024-03-01", (5000.4, chain), 5001.0, 0.05, "mid")
    assert mid["credit"] > inside["credit"], "the working price concedes half the spread to the mid"


def test_a_session_that_cannot_be_priced_names_why():
    chain = _chain(5000.4)
    assert m.session_row("d", (5000.4, {}), 5001.0, 0.05, "model") == "no short strike"
    dead = {**chain, (5015.0, "C"): {"bid": 0.0, "ask": 0.0, "delta": 0.1}}
    assert m.session_row("d", (5000.4, dead), 5001.0, 0.05, "model") == "a leg not two-sided"
    bare = _chain(5000.4, delta=False)
    assert m.session_row("d", (5000.4, bare), 5001.0, 0.05, "model") == "a leg's delta not stored"


# --------------------------------------------------------------------------- an invented store
SCHEMA = """
CREATE TABLE gex_quote_samples (id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, trade_date TEXT NOT NULL,
  ts REAL NOT NULL, expiration TEXT NOT NULL);
CREATE INDEX idx_gqs_sym_date_ts ON gex_quote_samples(symbol, trade_date, ts);
CREATE TABLE gex_quotes (sample_id INTEGER NOT NULL, side INTEGER NOT NULL, strike REAL NOT NULL,
  bid REAL NOT NULL, ask REAL NOT NULL, mid REAL NOT NULL, age_s REAL, delta REAL, delta_age_s REAL,
  greek_price REAL, greek_iv REAL, PRIMARY KEY (sample_id, side, strike)) WITHOUT ROWID;
CREATE TABLE gex_spot_history (symbol TEXT NOT NULL, trade_date TEXT NOT NULL, ts REAL NOT NULL,
  spot REAL NOT NULL);
CREATE INDEX idx_gsh_sym_date ON gex_spot_history(symbol, trade_date);
CREATE TABLE daily_closes (symbol TEXT NOT NULL, trade_date TEXT NOT NULL, close REAL NOT NULL,
  recorded_at REAL NOT NULL, source TEXT NOT NULL, PRIMARY KEY (symbol, trade_date));
"""


def _weekdays(start: str, n: int) -> list[str]:
    d, out = date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _ts(day: str, hhmm: str) -> float:
    return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=m.ET).timestamp()


def _build(path: Path, days: list[str], *, samples: int = 3, source: str = "thetadata:last_underlying",
           half_days: tuple[str, ...] = (), no_delta: tuple[str, ...] = ()) -> Path:  # fmt: skip
    """Each day: `samples` same-day samples ending at 15:55 (a half day stops at 12:55), spot 5000.4,
    and a store close of 4000 from `source`, which no official settlement would give."""
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    sid = 0
    for day in days:
        last = 12 * 60 + 55 if day in half_days else 15 * 60 + 55
        for i in range(samples):
            minute = last - (samples - 1 - i)
            ts = _ts(day, f"{minute // 60:02d}:{minute % 60:02d}")
            sid += 1
            conn.execute("INSERT INTO gex_quote_samples VALUES (?, 'SPX', ?, ?, ?)", (sid, day, ts, day))
            conn.execute("INSERT INTO gex_spot_history VALUES ('SPX', ?, ?, 5000.4)", (day, ts))
            conn.executemany(
                "INSERT INTO gex_quotes (sample_id, side, strike, bid, ask, mid, delta) "
                "VALUES (?,?,?,?,?,?,?)",
                [
                    (sid, 0 if r == "P" else 1, k, q["bid"], q["ask"], (q["bid"] + q["ask"]) / 2, q["delta"])
                    for (k, r), q in _chain(5000.4, delta=day not in no_delta).items()
                ],
            )
        conn.execute("INSERT INTO daily_closes VALUES ('SPX', ?, 4000.0, 0, ?)", (day, source))
    conn.commit()
    conn.close()
    return path


class _Rep:
    def split(self, *a, **k): ...
    def advance(self, *a, **k): ...


def _run(db: Path, closes: dict[str, float], smoke: bool = False):
    inputs = m.StoreInputs(smoke, db, closes=closes, rate=lambda _d: 0.05)
    conn = sqlite3.connect(db)
    try:
        return inputs, m.trades(inputs, conn, _Rep())
    finally:
        conn.close()


DAYS = _weekdays("2021-03-01", 12)


def test_every_session_settles_at_the_official_close_never_the_stores_last_print(tmp_path):
    db = _build(tmp_path / "s.db", DAYS)
    closes = {d: 5001.0 for d in DAYS[:-2]}  # the public file lacks the last two sessions
    _, fills = _run(db, closes)
    rows = fills.model[m.ARM]
    assert [r["date"] for r in rows] == DAYS[:-2]
    assert all(r["itm"] == 0 and r["close_vs_spot"] == 0.6 for r in rows), (
        "settled at 5001, not the store's 4000"
    )
    assert fills.extra["skips"] == {"no official close": 2}
    assert fills.extra["coverage"][m.ARM] == {"eligible": DAYS, "skipped": DAYS[-2:]}


def test_the_stores_close_settles_a_session_only_when_it_is_the_index_print(tmp_path):
    db = _build(tmp_path / "s.db", DAYS, source=m.SPEC["official"])
    _, fills = _run(db, {})
    rows = fills.model[m.ARM]
    assert len(rows) == len(DAYS) and all(r["itm"] == 2 for r in rows), "the store's own 4000, an index print"


def test_a_half_day_is_not_an_entry_and_a_missing_delta_counts_against_coverage(tmp_path):
    db = _build(tmp_path / "s.db", DAYS, half_days=(DAYS[2],), no_delta=(DAYS[4],))
    _, fills = _run(db, {d: 5001.0 for d in DAYS})
    cov = fills.extra["coverage"][m.ARM]
    assert DAYS[2] not in cov["eligible"] and cov["skipped"] == [DAYS[4]]
    assert fills.extra["skips"] == {"no 15:55 quote": 1, "a leg's delta not stored": 1}
    assert len(fills.model[m.ARM]) == len(fills.mid[m.ARM]) == len(DAYS) - 2


def test_a_smoke_reads_the_first_sessions_only(tmp_path):
    days = _weekdays("2021-03-01", m.SPEC["smoke_sessions"] + 5)
    db = _build(tmp_path / "s.db", days, samples=1)
    inputs, fills = _run(db, {d: 5001.0 for d in days}, smoke=True)
    assert inputs.sessions == len(fills.model[m.ARM]) == m.SPEC["smoke_sessions"]
    assert inputs.fingerprint()["sessions"] == m.SPEC["smoke_sessions"]


# --------------------------------------------------------------------------- the result
def _rows(days: list[str], net) -> list[dict]:
    return [
        {
            "date": d, "net": net(i), "cost": 5.0, "bp": 900.0, "days": 1, "rate": 0.05, "financed": 0.1,
            "credit": 100.0, "how": "settled", "itm": i % 2, "close_vs_spot": 1.0 if i % 3 else -1.0,
        }
        for i, d in enumerate(days)
    ]  # fmt: skip


LONG = _weekdays("2021-06-01", 300) + _weekdays("2023-01-02", 300)


def test_the_result_is_one_the_queue_can_record():
    rows = _rows(LONG, lambda i: 40.0 + i % 9)
    doc = json.loads(json.dumps(m.result_doc({m.ARM: rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {m.ARM: "pass"}


def test_too_many_unpriced_sessions_is_no_verdict():
    rows = _rows(LONG, lambda i: 40.0 + i % 9)
    lost = _weekdays("2025-01-06", 60)
    cov = {m.ARM: {"eligible": LONG + lost, "skipped": lost}}
    doc = m.result_doc({m.ARM: rows}, extra={"coverage": cov, "skips": {"no official close": 60}})
    assert doc["verdict"] == {m.ARM: "no verdict"}
    assert doc["beside"]["skips"] == {"no official close": 60}


def test_what_item_58_read_is_reported_apart_from_what_it_did_not():
    rows = _rows(LONG, lambda i: 40.0 + i % 9)
    got = m.report(rows)
    early = [d for d in LONG if d < m.SPEC["read_before"][0]]
    assert got["not_read_before"]["n"] == len(early) > 0
    assert got["read_by_item_58"]["n"] == len(LONG) - len(early)
    assert got["mean_at_stressed_costs"] == round(got["mean"] - 2.5, 2)
    assert len(got["worst"]) == m.SPEC["worst"] and got["worst"][0]["net"] == 40.0
    assert got["close_above_spot"]["n"] + got["close_at_or_below_spot"]["n"] == len(LONG)
    assert sum(got["legs_in_the_money"].values()) == len(LONG)


def test_the_study_does_not_go_quiet(tmp_path):
    days = _weekdays("2021-03-01", 6)
    db = _build(tmp_path / "s.db", days, samples=380)
    inputs = m.StoreInputs(False, db, closes={d: 5001.0 for d in days}, rate=lambda _d: 0.05)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item151-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_no_fix_is_logged_before_the_first_read():
    assert m.REPLAY_CORRECTIONS == ()
    assert pytest.approx(m.SPEC["stress"]) == 1.5
