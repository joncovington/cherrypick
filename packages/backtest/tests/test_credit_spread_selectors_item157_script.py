"""Item 157's script (credit_spread_selectors_item157.py): invented chains and entries only."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "credit_spread_selectors_item157",
    Path(__file__).resolve().parents[1] / "scripts" / "credit_spread_selectors_item157.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def _rows(n, net=10.0, start=2021):
    return [
        {
            "date": f"{start + i // 200}-{1 + (i // 20) % 12:02d}-{1 + i % 20:02d}",
            "net": net if i % 4 else -net / 2,
            "bp": 200.0,
            "days": 35,
            "rate": 0.0,
            "financed": 0.0,
        }
        for i in range(n)
    ]


def test_the_result_is_one_the_queue_can_record():
    doc = json.loads(json.dumps(m.result_doc({a: _rows(7) for a in m.JUDGED}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_plans_smokes_then_studies_and_fetches_nothing():
    assert [s["step"] for s in m.CHAIN] == ["plan", "smoke", "study"]


def test_eleven_judged_arms_and_the_reference_apart():
    assert len(m.JUDGED) == 11 and m.EARLY in m.JUDGED
    assert not any(a.startswith("ref") for a in m.JUDGED)
    assert {m.SELECTORS[a][1] for a in m.SELECTORS if a.endswith("-short") or a == "board-call"} == {"call"}


def test_the_names_leave_out_leveraged_funds_and_index_roots():
    assert not {"SOXL", "TQQQ", "VXX", "SPX", "SPXW", "XSP"} & set(m.NAMES)
    assert set(m.REFERENCE) <= set(m.NAMES)


# --------------------------------------------------------------------------- the calendar
def test_the_expiry_is_the_latest_monthly_30_to_45_days_out():
    assert m.expiry_for("2024-01-02") == "2024-02-16"
    assert m.expiry_for("2024-01-25") is None or m.expiry_for("2024-01-25") >= "2024-02-24"


def test_exclusions():
    assert (
        m.excluded("2024-01-02", "2024-02-16", "put", ["2024-01-25"], [], False)
        == "earnings report inside the trade"
    )
    assert m.excluded("2024-01-02", "2024-02-16", "call", [], ["2024-02-01"], False).startswith("ex-dividend")
    assert m.excluded("2024-01-02", "2024-02-16", "put", [], ["2024-02-01"], False) is None
    assert m.excluded("2024-01-02", "2024-02-16", "put", [], [], True).startswith("suspected")


# --------------------------------------------------------------------------- the structure
def _chain(session="2024-01-02", expiry="2024-02-16", spot=100.0, puts=None, calls=None):
    """A chain whose parity forward is `spot`: three strikes at and above 100 priced so K + C - P = spot,
    and no other out-of-the-money put than `puts`."""
    rows = []
    for k in (100.0, 101.0, 102.0):
        p = 3.0 + (k - 100.0)
        c = p + spot - k
        rows += [(k, "PUT", p - 0.1, p + 0.1), (k, "CALL", c - 0.1, c + 0.1)]
    rows += [(k, "PUT", b, a) for k, (b, a) in (puts or {}).items()]
    rows += [(k, "CALL", b, a) for k, (b, a) in (calls or {}).items()]
    return Chain(rows, session, expiry)


def test_the_pair_is_the_one_nearest_a_third_of_the_width():
    # At the working price 98/97 is 0.35 on 1 wide, 98/96 0.65 on 2 (0.325), 98/95 0.90 on 3 (0.30):
    # 98/96 is nearest a third, though not the narrowest.
    ch = _chain(
        puts={98.0: (1.95, 2.05), 97.0: (1.55, 1.65), 96.0: (1.25, 1.35), 95.0: (1.0, 1.1), 94.0: (0.9, 1.0)}
    )
    got = m.pick(ch, "put")
    assert (got["short"]["strike"], got["long"]["strike"]) == (98.0, 96.0)
    assert m.CREDIT_SHARE[0] <= got["credit"] / got["width"] <= m.CREDIT_SHARE[1]


def test_no_pair_past_the_max_loss_or_outside_the_share():
    wide = _chain(puts={98.0: (4.25, 4.35), 88.0: (0.95, 1.05)})  # a third of 10 wide: loss above 350
    assert m.pick(wide, "put") is None
    thin = _chain(puts={98.0: (0.95, 1.05), 96.0: (0.85, 0.95)})  # credit a twentieth of the width
    assert m.pick(thin, "put") is None


def test_settlement_caps_at_the_width_and_counts_itm_legs():
    legs = {"short": {"strike": 98.0}, "long": {"strike": 95.0}, "width": 3.0}
    assert m.settle_value("put", legs, 100.0) == (0.0, 0)
    assert m.settle_value("put", legs, 97.0) == (1.0, 1)
    assert m.settle_value("put", legs, 90.0) == (3.0, 2)
    call = {"short": {"strike": 102.0}, "long": {"strike": 105.0}, "width": 3.0}
    assert m.settle_value("call", call, 103.5) == (1.5, 1)


PUTS = {98.0: (1.95, 2.05), 95.0: (1.0, 1.1)}


def _path(exp_spot, mid_days=()):
    path = {"2024-01-02": _chain(puts=PUTS)}
    for day, (b98, b95) in mid_days:
        path[day] = _chain(session=day, puts={98.0: b98, 95.0: b95})
    path["2024-02-16"] = _chain(session="2024-02-16", spot=exp_spot, puts=PUTS)
    return path


def test_a_held_spread_settles_at_the_expiry_forward():
    t = m.trade("AAPL", "put", "2024-01-02", "2024-02-16", _path(100.0), early=False)
    assert t["how"] == "expiry" and t["exit"] == "2024-02-16"
    assert t["net"] == pytest.approx(
        t["credit"] * 100 - m.fees.ic_open_fee("AAPL", 1, legs=2, sell_legs=1, ndigits=4), abs=0.01
    )


def test_the_stock_close_settles_ahead_of_the_chain_forward():
    # The forward says the spread expires worthless; the close (96.5) puts the short in the money.
    t = m.trade("AAPL", "put", "2024-01-02", "2024-02-16", _path(100.0), early=False, close=96.5)
    assert t["f1"] == 96.5 and t["net"] < 0
    assert (
        m.trade(
            "AAPL",
            "put",
            "2024-01-02",
            "2024-02-16",
            {"2024-01-02": _chain(puts=PUTS)},
            early=False,
            close=96.5,
        )["how"]
        == "expiry"
    )


def test_the_early_exit_takes_half_the_credit():
    cheap = (("2024-01-20", ((0.6, 0.7), (0.2, 0.3))),)
    t = m.trade("AAPL", "put", "2024-01-02", "2024-02-16", _path(100.0, cheap), early=True)
    assert t["how"] == "half" and t["exit"] == "2024-01-20"


def test_the_early_exit_closes_at_21_days_else():
    dear = (("2024-01-20", ((1.95, 2.05), (1.0, 1.1))), ("2024-01-26", ((1.95, 2.05), (1.0, 1.1))))
    t = m.trade("AAPL", "put", "2024-01-02", "2024-02-16", _path(100.0, dear), early=True)
    assert t["how"] == "days" and t["exit"] == "2024-01-26"


def test_a_missing_chain_is_a_skip_and_no_pair_is_no_trade():
    assert m.trade("AAPL", "put", "2024-01-02", "2024-02-16", {}, early=False) == {"skip": "no entry chain"}
    path = {"2024-01-02": _chain(puts=PUTS)}
    assert m.trade("AAPL", "put", "2024-01-02", "2024-02-16", path, early=False) == {
        "skip": "no settlement close"
    }
    assert "none" in m.trade("AAPL", "put", "2024-01-02", "2024-02-16", {"2024-01-02": _chain()}, early=False)


def test_board_signals_are_fresh_crossings_on_liquid_members():
    dates = ["d0", "d1", "d2", "d3"]
    counts = {"d0": (2, 0), "d1": (3, 0), "d2": (4, 3), "d3": (1, 1)}
    got = m.board_signals(dates, [True] * 4, [2e8] * 4, counts)
    assert got == [(1, "put"), (2, "call")]
    assert m.board_signals(dates, [True] * 4, [5e7] * 4, counts) == []


# --------------------------------------------------------------------------- the store
def _small_store(tmp_path):
    db = tmp_path / "eod.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE eod_chain_quotes (symbol TEXT, session TEXT, expiration TEXT, strike REAL, right TEXT, "
        "bid REAL, ask REAL, close REAL, volume INTEGER, bid_size INTEGER)"
    )
    conn.execute("CREATE INDEX q ON eod_chain_quotes (symbol, expiration, session)")
    conn.execute(
        "CREATE TABLE eod_chain_paths (symbol TEXT, expiration TEXT, start TEXT, through TEXT, status TEXT, "
        "sessions INTEGER, rows INTEGER, detail TEXT, fetched_at REAL)"
    )
    entries, requests = [], []
    ch = _chain(puts=PUTS)
    strikes = [(k, r, q["bid"], q["ask"]) for r in ("P", "C") for k, q in ch.by[r].items()]
    for n in range(8):
        sym = f"N{n}"
        for day in ("2024-01-02", "2024-01-10", "2024-01-26", "2024-02-16"):
            for k, r, b, a in strikes:
                conn.execute(
                    "INSERT INTO eod_chain_quotes VALUES (?, ?, '2024-02-16', ?, ?, ?, ?, 0, 0, 0)",
                    (sym, day, k, "PUT" if r == "P" else "CALL", b, a),
                )
        conn.executemany(
            "INSERT INTO eod_chain_quotes VALUES (?, '2024-01-02', '2024-03-15', ?, 'PUT', 1, 1.1, 0, 0, 0)",
            [(sym, 50.0 + i) for i in range(300)],
        )
        p = {"symbol": sym, "expiration": "2024-02-16", "start": "2023-12-01", "through": "2024-02-16"}
        requests.append(p)
        for arm in ("reversion", m.EARLY, "ref-put"):
            entries.append(
                {
                    "arm": arm,
                    "symbol": sym,
                    "side": "put",
                    "entry": "2024-01-02",
                    "expiry": "2024-02-16",
                    "path": p,
                }
            )
    entries.append(
        {
            "arm": "reversion",
            "symbol": "N0",
            "side": "put",
            "entry": "2024-01-03",
            "expiry": "2024-02-16",
            "path": None,
        }
    )
    conn.commit()
    conn.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": requests}), encoding="utf-8")
    (tmp_path / m.ENTRIES).write_text(json.dumps({"entries": entries, "dropped": {}}), encoding="utf-8")
    inputs = Inputs(tmp_path / "path_requests.json")
    inputs.smoke = False
    return inputs, db


def test_the_study_prices_the_planned_entries(tmp_path):
    inputs, db = _small_store(tmp_path)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item157-test") as rep:
            got = m.trades(inputs, conn, rep, results=tmp_path, rate=lambda d: 0.05)
    finally:
        conn.close()
    assert len(got.model["reversion"]) == 8 and len(got.model[m.EARLY]) == 8
    assert len(got.extra["reference"]["ref-put"]) == 8
    assert got.extra["coverage"]["reversion"]["skipped"] == ["2024-01-03"]
    assert len(got.extra["coverage"]["reversion"]["eligible"]) == 9


def test_the_study_does_not_go_quiet(tmp_path):
    inputs, db = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item157-stall") as rep:
                m.trades(inputs, conn, rep, results=tmp_path, rate=lambda d: 0.05)
        finally:
            conn.close()
    guard.assert_quiet()
