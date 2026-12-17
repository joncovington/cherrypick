"""Item 162's script (premium_map_fill_item162.py): invented chains and closes only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "premium_map_fill_item162.py"
_spec = importlib.util.spec_from_file_location("premium_map_fill_item162", SCRIPT)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def _chain(spot=1000.0, spread=0.0, step=5.0, n=12):
    """A linear-payoff chain: calls worth max(spot - K, 0) plus a little time, puts the same. Each
    quote is mid +/- spread / 2."""
    out = {}
    for i in range(-n, n + 1):
        k = spot + i * step
        c = max(spot - k, 0.0) + 2.0 * (1 - abs(i) / (n + 1))
        p = max(k - spot, 0.0) + 2.0 * (1 - abs(i) / (n + 1))
        out[(k, "C")] = (c - spread / 2, c + spread / 2)
        out[(k, "P")] = (p - spread / 2, p + spread / 2)
    return out


def test_with_no_spread_the_fill_is_the_mid():
    got = m.implied_inside(m.digitals(_chain(), 1000.0), 1000.0, 0.005)
    assert got is not None and got[0] == pytest.approx(got[1]) and 0 < got[0] < 1


def test_the_buyer_pays_more_than_the_mid():
    mid, fill = m.implied_inside(m.digitals(_chain(spread=0.2), 1000.0), 1000.0, 0.005)
    assert fill > mid


def test_the_buy_curve_takes_the_long_legs_ask_and_the_short_legs_bid():
    chain = {(995.0, "P"): (1.0, 1.2), (1000.0, "P"): (2.0, 2.2), (1005.0, "P"): (4.0, 4.4),
             (995.0, "C"): (9.0, 9.2), (1000.0, "C"): (5.0, 5.2), (1005.0, "C"): (2.0, 2.4)}  # fmt: skip
    below = m.digitals(chain, 1001.0)  # K = 1000 sits below spot: the puts
    assert below["buy"] == [(1000.0, pytest.approx(1 - (4.0 - 1.2) / 10))]
    assert below["sell"] == [(1000.0, pytest.approx(1 - (4.4 - 1.0) / 10))]
    above = m.digitals(chain, 999.0)  # at or above spot: the calls
    assert above["buy"] == [(1000.0, pytest.approx((9.2 - 2.0) / 10))]
    assert above["sell"] == [(1000.0, pytest.approx((9.0 - 2.4) / 10))]


def test_a_one_sided_neighbour_leaves_the_strike_out():
    chain = _chain()
    chain[(1005.0, "C")] = (None, 1.0)
    ks = [k for k, _ in m.digitals(chain, 1000.0)["buy"]]
    assert 1000.0 not in ks and 1010.0 not in ks


def test_realised_is_the_settlement_inside_the_band():
    chains = {"13:30": (1000.0, _chain())}
    inside = {r["cell"]: r["realised"] for r in m.session_rows(chains, "2024-01-02", 1002.5)}
    assert inside["1330-0.1"] == inside["1330-0.2"] == 0.0 and inside["1330-0.3"] == 1.0


# --------------------------------------------------------------------------- the judgement
def _rows(cells, days, gap):
    return [{"date": d, "cell": c, "gap_fill": gap(i), "gap_mid": 0.0, "implied_mid": 0.5,
             "implied_fill": 0.5, "realised": 1.0} for c in cells for i, d in enumerate(days)]  # fmt: skip


DAYS = [f"{y}-{mo:02d}-{d:02d}" for y in range(2021, 2026) for mo in range(1, 13) for d in (5, 12, 19, 26)]


def test_a_steady_positive_fill_gap_passes_and_a_negative_one_fails():
    rows = _rows(m.CELLS[:1], DAYS, lambda i: 0.1 + 0.05 * (i % 3))
    rows += _rows(m.CELLS[1:], DAYS, lambda i: -0.1 + 0.05 * (i % 3))
    arms = m.judge(rows, DAYS)
    assert arms[m.CELLS[0]]["verdict"] == "pass"
    assert arms[m.CELLS[1]]["verdict"] == "fail"


def test_a_gap_in_one_half_only_fails_the_halves():
    rows = _rows(m.CELLS[:1], DAYS, lambda i: (0.3 if DAYS[i] < "2023-07-01" else -0.1) + 0.05 * (i % 3))
    a = m.judge(rows, DAYS)[m.CELLS[0]]
    assert a["checks"]["t"] and not a["checks"]["halves"] and a["verdict"] == "fail"


def test_most_years_must_be_positive():
    sign = {"2021": 1, "2022": -1, "2023": 1, "2024": -1, "2025": -1}
    rows = _rows(m.CELLS[:1], DAYS, lambda i: (0.6 if sign[DAYS[i][:4]] > 0 else -0.05) + 0.01 * (i % 3))
    a = m.judge(rows, DAYS)[m.CELLS[0]]
    assert not a["checks"]["years"]


def test_holm_across_the_cells_refuses_a_marginal_t():
    rows = _rows(m.CELLS[:1], DAYS, lambda i: 0.048 + (0.3 if i % 2 else -0.3))
    a = m.judge(rows, DAYS)[m.CELLS[0]]
    assert 2.0 <= a["t"] < 3.3 and a["checks"]["t"] and not a["checks"]["holm"]


def test_too_few_sessions_is_no_verdict_and_unpriced_sessions_cap_a_pass():
    few = m.judge(_rows(m.CELLS[:1], DAYS[:150], lambda i: 0.1 + 0.05 * (i % 3)), DAYS[:150])
    assert few[m.CELLS[0]]["verdict"] == "no verdict"
    gappy = m.judge(_rows(m.CELLS[:1], DAYS[:225], lambda i: 0.1 + 0.05 * (i % 3)), DAYS)
    assert gappy[m.CELLS[0]]["verdict"] == "no verdict"


def test_the_result_is_one_the_queue_can_record():
    run = {"rows": _rows(m.CELLS, DAYS, lambda i: 0.1 + 0.05 * (i % 3)), "eligible": DAYS, "no_close": []}
    doc = json.loads(json.dumps(m.result_doc(run), default=str))
    rule = studyresult.declared_rule(SCRIPT.read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert len(doc["arms"]) == 52
    smoke = json.loads(json.dumps(m.result_doc(run, smoke=True), default=str))
    assert studyresult.problems(smoke, rule) == []


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


# --------------------------------------------------------------------------- the store
def _small_store(tmp_path):
    """Many quote rows under few samples, and other days' spots, so a scan costs far more than a seek."""
    path = tmp_path / "SPX-60s-full.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE gex_spot_history (symbol TEXT, trade_date TEXT, ts REAL, spot REAL);"
        "CREATE INDEX s1 ON gex_spot_history(symbol, trade_date, ts);"
        "CREATE TABLE gex_quote_samples (id INTEGER PRIMARY KEY, symbol TEXT, trade_date TEXT, ts REAL,"
        " expiration TEXT);"
        "CREATE INDEX q1 ON gex_quote_samples(symbol, trade_date);"
        "CREATE TABLE gex_quotes (sample_id INTEGER, side INTEGER, strike REAL, bid REAL, ask REAL);"
        "CREATE INDEX q2 ON gex_quotes(sample_id);"
        "CREATE TABLE daily_closes (symbol TEXT, trade_date TEXT, close REAL);"
        "CREATE TABLE vendor_sessions (symbol TEXT, trade_date TEXT, status TEXT);"
    )
    sid = 0
    for day in ("2024-03-04", "2024-03-05", "2024-03-06", "2024-03-07"):
        conn.execute("INSERT INTO vendor_sessions VALUES ('SPX', ?, 'complete')", (day,))
        conn.execute("INSERT INTO daily_closes VALUES ('SPX', ?, 1000.0)", (day,))
        for h in range(9, 16):
            for mm in range(60):
                ts = datetime.fromisoformat(f"{day}T{h:02d}:{mm:02d}:00").replace(tzinfo=m.ET).timestamp()
                conn.execute("INSERT INTO gex_spot_history VALUES ('SPX', ?, ?, 1000.0)", (day, ts))
                sid += 1
                conn.execute("INSERT INTO gex_quote_samples VALUES (?, 'SPX', ?, ?, ?)", (sid, day, ts, day))
                for (k, right), (b, a) in _chain(spread=0.2).items():
                    conn.execute(
                        "INSERT INTO gex_quotes VALUES (?,?,?,?,?)", (sid, int(right == "C"), k, b, a)
                    )
    conn.commit()
    conn.close()
    return path


def test_the_study_does_not_go_quiet(tmp_path):
    db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item162-stall") as rep:
                run = m.study(conn, False, rep)
        finally:
            conn.close()
    guard.assert_quiet()
    assert len(run["eligible"]) == 4 and {r["cell"] for r in run["rows"]} == set(m.CELLS)
