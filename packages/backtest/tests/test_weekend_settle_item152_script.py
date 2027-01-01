"""Item 152's script (weekend_settle_item152.py): an invented store only, the vendor's never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import calendar as cal
from cherrypick.core import progress, studyresult
from cherrypick.core.intradaychains import IntradayChains
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "weekend_settle_item152", Path(__file__).resolve().parents[1] / "scripts" / "weekend_settle_item152.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def _old():
    spec = importlib.util.spec_from_file_location(
        "item110", Path(m.__file__).with_name("weekend_put_spread_item110.py")
    )
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    return old


def test_the_declared_rule_is_one_read_on_three_bars():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == [] and "holdout_min_n" not in m.RULE and "holm" not in m.RULE
    assert m.RULE["delta"] is True and m.RULE["tail"] == {
        "per_year": "sample", "resamples": 10_000, "seed": 152, "max_ratio": 2.0,
    }  # fmt: skip
    assert m.RULE["coverage"] == {"max_skipped_share": 0.10}


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


# --------------------------------------------------------------------------- an invented chain
SPOT = 5000.0


def _chain(spot: float = SPOT, *, delta: bool = True) -> dict:
    """Strikes every 5 points: call and put a dime wide around an invented value, puts with a delta
    falling from -0.5 at spot by 0.01 a point."""
    out = {}
    for k in range(int(spot) - 100, int(spot) + 105, 5):
        time = 30.0 / (1 + abs(k - spot) / 15)
        call, put = max(0.0, spot - k) + time, max(0.0, k - spot) + time
        dp = max(-0.99, min(-0.01, -0.5 - (k - spot) / 100))
        out[(float(k), "C")] = {"bid": round(call - 0.05, 2), "ask": round(call + 0.05, 2), "delta": dp + 1}
        out[(float(k), "P")] = {
            "bid": round(put - 0.05, 2), "ask": round(put + 0.05, 2), "delta": dp if delta else None,
        }  # fmt: skip
    return out


def test_the_structure_and_its_arithmetic_are_item_110s_settle_arm():
    old = _old()
    assert (m.SPEC["entry"], m.SPEC["short_delta"], m.SPEC["width"]) == (
        old.ENTRY_TIME, old.SHORT_DELTA, old.WIDTH,
    )  # fmt: skip
    chain = _chain()
    with_spot = {k: {**q, "underlying": SPOT} for k, q in chain.items()}
    for settle in (5050.0, 4985.0, 4900.0):
        was = old.trade({"15:50": with_spot}, {}, settle, at="15:50", delta=0.40, width=25, fill="model")
        now = m.entry_row("2024-03-01", "2024-03-04", chain, settle, 0.05, "model")
        assert now["short"] == was["short"] and now["bp"] == was["bp"]
        assert (now["net"], now["cost"]) == (was["arms"]["settle"]["net"], was["arms"]["settle"]["cost"])
        assert now["financed"] == old.kit_row("2024-03-01", "2024-03-04", was, "settle", 0.05)["financed"]


def test_the_spot_is_the_expirys_parity_forward():
    assert m.spot_of(_chain(5003.0)) == 5003.0
    assert m.spot_of({k: q for k, q in _chain().items() if k[1] == "P"}) is None


def test_the_short_is_the_forty_delta_put_with_the_long_twenty_five_under():
    row = m.entry_row("2024-03-01", "2024-03-04", _chain(), 5050.0, 0.05, "model")
    assert row["short"] == 4990.0 and row["days"] == 3 and row["how"] == "settled 0 itm"
    assert row["bp"] == round(2500.0 - row["credit"], 2)
    mid = m.entry_row("2024-03-01", "2024-03-04", _chain(), 5050.0, 0.05, "mid")
    assert mid["net"] > row["net"], "the verdict fill concedes slippage to the mid"
    lost = m.entry_row("2024-03-01", "2024-03-04", _chain(), 4900.0, 0.05, "model")
    assert lost["itm"] == 2 and lost["net"] == round(lost["credit"] - 2500.0 - lost["cost"], 2)


def test_an_entry_that_cannot_be_priced_names_why():
    assert m.entry_row("d", "e", {}, 5000.0, 0.05, "model") == "no entry quote"
    puts = {k: q for k, q in _chain().items() if k[1] == "P"}
    assert m.entry_row("2024-03-01", "2024-03-04", puts, 5000.0, 0.05, "model") == "no spot at entry"
    bare = _chain(delta=False)
    assert m.entry_row("2024-03-01", "2024-03-04", bare, 5000.0, 0.05, "model") == "no short put"
    holed = {k: q for k, q in _chain().items() if k != (4965.0, "P")}
    assert m.entry_row("2024-03-01", "2024-03-04", holed, 5000.0, 0.05, "model").startswith("long put")


def test_the_entries_are_full_sessions_whose_closure_spans_a_saturday():
    week = ["2024-03-25", "2024-03-26", "2024-03-27", "2024-03-28", "2024-04-01"]  # Good Friday shut
    assert m.entries(week) == [("2024-03-28", "2024-04-01")], "the Thursday before a Friday holiday"
    assert m.entries(["2024-11-29"]) == [], "a 13:00 close is never an entry"
    assert m.entries(["2024-03-01"]) == [("2024-03-01", "2024-03-04")]


# --------------------------------------------------------------------------- an invented store
SCHEMA = """
CREATE TABLE intraday_chain_quotes (
    symbol TEXT NOT NULL, session TEXT NOT NULL, expiration TEXT NOT NULL, bar TEXT NOT NULL,
    strike REAL NOT NULL, right TEXT NOT NULL,
    bid REAL, ask REAL, delta REAL, iv REAL, underlying REAL,
    PRIMARY KEY (symbol, session, expiration, bar, strike, right));
CREATE TABLE intraday_chain_requests (
    symbol TEXT NOT NULL, session TEXT NOT NULL, expiration TEXT NOT NULL,
    start TEXT NOT NULL, "end" TEXT NOT NULL, interval TEXT NOT NULL,
    status TEXT NOT NULL, rows INTEGER NOT NULL DEFAULT 0, bars INTEGER NOT NULL DEFAULT 0,
    detail TEXT, fetched_at REAL NOT NULL,
    PRIMARY KEY (symbol, session, expiration, start, "end", interval));
"""


def _fridays(start: str, n: int) -> list[str]:
    d, out = date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() == 4 and cal.is_trading_day(d) and not cal.is_early_close(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _monday(day: str) -> str:
    return cal.next_trading_day(date.fromisoformat(day)).isoformat()


def _build(
    path: Path, days: list[str], *, bars: tuple[str, ...] = ("15:50",), no_quote=(), no_delta=()
) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    for day in days:
        exp = _monday(day)
        conn.execute(
            "INSERT INTO intraday_chain_requests "
            "VALUES ('SPXW', ?, ?, '09:30', '16:00', '1m', 'complete', 1, 1, NULL, 0)",
            (day, exp),
        )
        if day in no_quote:
            continue
        for bar in bars:
            conn.executemany(
                "INSERT INTO intraday_chain_quotes "
                "(symbol, session, expiration, bar, strike, right, bid, ask, delta) "
                "VALUES ('SPXW', ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (day, exp, bar, k, r, q["bid"], q["ask"], q["delta"])
                    for (k, r), q in _chain(delta=day not in no_delta).items()
                ],
            )
    conn.commit()
    conn.close()
    return path


class _Rep:
    def split(self, *a, **k): ...
    def advance(self, *a, **k): ...


def _run(db: Path, closes: dict[str, float], smoke: bool = False):
    inputs = m.StoreInputs(smoke, closes=closes, rate=lambda _d: 0.05)
    conn = sqlite3.connect(db)
    try:
        return inputs, m.trades(inputs, IntradayChains(conn), _Rep())
    finally:
        conn.close()


DAYS = _fridays("2021-03-05", 14)


def test_each_weekend_settles_at_the_expirys_official_close(tmp_path):
    db = _build(tmp_path / "n.db", DAYS)
    closes = {_monday(d): 5050.0 for d in DAYS}
    del closes[_monday(DAYS[3])]
    _, fills = _run(db, closes)
    rows = fills.model[m.ARM]
    assert [r["date"] for r in rows] == [d for d in DAYS if d != DAYS[3]]
    assert all(
        r["itm"] == 0
        and r["days"] == (date.fromisoformat(_monday(r["date"])) - date.fromisoformat(r["date"])).days
        for r in rows
    )
    assert fills.extra["skips"] == {"no official close at expiry": 1}
    assert fills.extra["coverage"][m.ARM] == {"eligible": DAYS, "skipped": [DAYS[3]]}
    assert len(fills.mid[m.ARM]) == len(rows)


def test_an_entry_past_the_last_official_close_has_not_settled_and_is_not_an_entry(tmp_path):
    db = _build(tmp_path / "n.db", DAYS)
    closes = {_monday(d): 5050.0 for d in DAYS[:-2]}
    inputs, fills = _run(db, closes)
    assert inputs.entries == len(DAYS) - 2 == len(fills.model[m.ARM])
    assert fills.extra["skips"] == {} and fills.extra["coverage"][m.ARM]["skipped"] == []


def test_an_entry_with_no_quote_or_no_delta_counts_against_coverage(tmp_path):
    db = _build(tmp_path / "n.db", DAYS, no_quote=(DAYS[1],), no_delta=(DAYS[5],))
    _, fills = _run(db, {_monday(d): 5050.0 for d in DAYS})
    assert fills.extra["skips"] == {"no entry quote": 1, "no short put": 1}
    assert fills.extra["coverage"][m.ARM]["skipped"] == [DAYS[1], DAYS[5]]


def test_a_smoke_reads_the_first_entries_only(tmp_path):
    db = _build(tmp_path / "n.db", DAYS)
    inputs, fills = _run(db, {_monday(d): 5050.0 for d in DAYS}, smoke=True)
    assert inputs.entries == len(fills.model[m.ARM]) == m.SPEC["smoke_entries"]
    assert inputs.fingerprint()["entries"] == m.SPEC["smoke_entries"]


def test_the_official_closes_are_the_public_files_then_the_stores_index_print(tmp_path):
    db = tmp_path / "z.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE daily_closes (symbol TEXT, trade_date TEXT, close REAL, recorded_at REAL, source TEXT)"
    )
    conn.executemany(
        "INSERT INTO daily_closes VALUES ('SPX', ?, ?, 0, ?)",
        [
            ("2021-03-08", 1.0, "thetadata:last_underlying"),
            ("2024-03-04", 2.0, m.SPEC["official"]),
            ("2024-03-11", 3.0, m.SPEC["official"]),
        ],
    )
    conn.commit()
    conn.close()
    got = m.official_closes(db, {"2019-12-31": 9.0, "2024-03-04": 5100.0})
    assert got == {"2024-03-04": 5100.0, "2024-03-11": 3.0}, (
        "never the vendor's last print, never before the window"
    )


# --------------------------------------------------------------------------- the result
def _rows(days: list[str], net) -> list[dict]:
    return [
        {
            "date": d, "net": net(i), "cost": 4.0, "bp": 1500.0, "days": 3 if i % 10 else 4, "rate": 0.05,
            "financed": 5.0, "credit": 1000.0, "how": "settled 0 itm", "itm": i % 3, "short": 4990.0,
        }
        for i, d in enumerate(days)
    ]  # fmt: skip


LONG = _fridays("2020-01-03", 330)


def test_the_result_is_one_the_queue_can_record():
    rows = _rows(LONG, lambda i: 120.0 + i % 11)
    doc = json.loads(json.dumps(m.result_doc({m.ARM: rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {m.ARM: "pass"}


def test_too_many_unpriced_entries_is_no_verdict():
    rows = _rows(LONG[:280], lambda i: 120.0 + i % 11)
    cov = {m.ARM: {"eligible": LONG, "skipped": LONG[280:]}}
    doc = m.result_doc({m.ARM: rows}, extra={"coverage": cov, "skips": {"no entry quote": 50}})
    assert doc["verdict"] == {m.ARM: "no verdict"} and doc["beside"]["skips"] == {"no entry quote": 50}


def test_what_item_110_read_is_reported_apart_from_what_it_did_not():
    rows = _rows(LONG, lambda i: 120.0 + i % 11)
    got = m.report(rows)
    lo, hi = m.SPEC["read_before"]
    fresh = [d for d in LONG if d < lo or d > hi]
    assert got["not_read_before"]["n"] == len(fresh) > 100
    assert got["read_by_item_110"]["n"] == len(LONG) - len(fresh)
    assert got["mean_at_stressed_costs"] == round(got["mean"] - 2.0, 2)
    assert got["three_day_closures"]["n"] + got["longer_closures"]["n"] == len(LONG)
    assert len(got["worst"]) == m.SPEC["worst"] and "financed" in got["worst"][0]
    assert got["mean_financed_delta"] == 5.0


def test_the_study_does_not_go_quiet(tmp_path):
    days = _fridays("2021-03-05", 6)
    bars = tuple(f"{h:02d}:{mm:02d}" for h in range(10, 16) for mm in range(0, 60, 2)) + ("15:50",)
    db = _build(tmp_path / "n.db", days, bars=tuple(sorted(set(bars))))
    inputs = m.StoreInputs(False, closes={_monday(d): 5050.0 for d in days}, rate=lambda _d: 0.05)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item152-stall") as rep:
                m.trades(inputs, IntradayChains(conn), rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_no_fix_is_logged_before_the_first_read():
    assert m.REPLAY_CORRECTIONS == () and m.COSTS == {}
