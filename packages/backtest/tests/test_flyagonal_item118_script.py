"""Item 118's script (flyagonal_item118.py): invented chains only, the stores never read."""

from __future__ import annotations

import importlib.util
import json
import math
import sqlite3
from datetime import date
from pathlib import Path

import pytest
from cherrypick.core import progress, studyresult
from cherrypick.core.intradaychains import IntradayChains
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "flyagonal_item118", Path(__file__).resolve().parents[1] / "scripts" / "flyagonal_item118.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    # The queue records the verdict only from this shape, and holds the smoke to it.
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0,
         "cost": 0.5, "how": "time", "move": 0.001 * (d - 5), "fills": {}, "variants": {}}
        for d in range(2, 9)
    ]  # fmt: skip
    coverage = {"placed": {"eligible": [r["date"] for r in rows], "skipped": []}}
    doc = json.loads(json.dumps(m.result_doc({"placed": rows}, coverage), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_plans_smokes_and_studies_with_no_fetch():
    # The full set's near and middle stores already hold the span, so nothing is fetched.
    assert [s["step"] for s in m.CHAIN] == ["plan", "smoke", "study"]
    assert not any("fetch" in json.dumps(s) for s in m.CHAIN)


# --------------------------------------------------------------------------- the calendar
def test_a_week_enters_monday_into_the_friday_eleven_days_out():
    w = m.week(date(2024, 6, 3))
    assert w == {"entry": "2024-06-03", "short": "2024-06-14", "long": "2024-06-17", "exit": "2024-06-11"}


def test_a_monday_holiday_moves_the_entry_to_tuesday():
    assert m.week(date(2024, 1, 15))["entry"] == "2024-01-16"  # Martin Luther King Jr. Day


def test_a_friday_holiday_moves_the_short_expiry_to_thursday():
    w = m.week(date(2024, 3, 18))  # Good Friday 2024-03-29
    assert (w["short"], w["long"]) == ("2024-03-28", "2024-04-01")


def test_a_short_expiry_on_an_early_close_is_not_entered():
    assert m.week(date(2024, 11, 18)) is None  # its Friday is the day after Thanksgiving


def test_an_early_close_monday_moves_the_entry_past_it():
    # 2029-12-24 is a Monday early close and 12-25 a holiday: the week enters on the Wednesday.
    assert m.entry_session(date(2029, 12, 24)) == date(2029, 12, 26)


def test_the_time_exit_is_fifteen_minutes_before_an_early_close():
    assert m.exit_bar(date(2024, 11, 29)) == "12:45"
    assert m.exit_bar(date(2024, 6, 11)) == "15:45"


def test_each_expiry_is_read_from_the_part_that_holds_its_days_out():
    assert m.store_for("2024-06-03", "2024-06-10") == "near"  # 7 days
    assert m.store_for("2024-06-03", "2024-06-11") == "mid"  # 8 days
    assert m.store_for("2024-06-03", "2024-06-03") is None


def test_the_marks_run_on_the_five_minute_grid_from_after_entry():
    w = m.week(date(2024, 6, 3))
    ms = m.marks(w)
    assert ms[0] == ("2024-06-03", "12:35")
    assert ms[-1] == ("2024-06-13", "15:55")
    assert all(int(b[-2:]) % 5 == 0 for _, b in ms)


# --------------------------------------------------------------------------- the position
def test_max_loss_matches_the_placed_trade_on_screen():
    # SPY 734/740x2/747 calls on Dec 11, -726 put Dec 11 / +725 put Dec 14, at his limits 0.30 + 0.23:
    # the platform showed $462 for three; at intrinsic it is $153 for one.
    legs = [
        ("a", "C", 734.0, 1),
        ("a", "C", 740.0, -2),
        ("a", "C", 747.0, 1),
        ("a", "P", 726.0, -1),
        ("b", "P", 725.0, 1),
    ]
    assert m.max_loss(legs, 53.0) == pytest.approx(153.0)


def _chain(spot: float, days: float, *, step: float = 5.0, width: int = 30) -> dict:
    """An invented chain: Black-Scholes at 20% vol, r = 0, bid/ask a dime either side of mid."""
    out = {}
    t = max(days, 0.1) / 365
    for i in range(-width, width + 1):
        k = round(spot / step) * step + i * step
        d1 = (math.log(spot / k) + 0.02 * t) / (0.2 * math.sqrt(t))
        nd1 = 0.5 * (1 + math.erf(d1 / math.sqrt(2)))
        nd2 = 0.5 * (1 + math.erf((d1 - 0.2 * math.sqrt(t)) / math.sqrt(2)))
        call = spot * nd1 - k * nd2
        put = call - spot + k
        for r, px, d in (("C", call, nd1), ("P", put, nd1 - 1)):
            mid = max(px, 0.05)
            out[(k, r)] = {"bid": round(mid - 0.1, 2) if mid > 0.1 else 0.0, "ask": round(mid + 0.1, 2),
                           "delta": d, "underlying": spot}  # fmt: skip
    return out


def test_the_shorts_are_placed_by_delta_and_the_wings_by_share_of_spot():
    w = m.week(date(2024, 6, 3))
    short, long = _chain(5000.0, 11), _chain(5000.0, 14)
    legs = m.build(w, short, long, 5000.0, {})
    (_, _, lo, _), (_, _, mid, n), (_, _, up, _), (_, _, sp, _), (le, _, lp, _) = legs
    assert n == -2
    assert abs(short[(mid, "C")]["delta"] - 0.39) < 0.05
    assert abs(short[(sp, "P")]["delta"] + 0.40) < 0.05
    assert mid - lo == pytest.approx(round(0.0082 * 5000 / 5) * 5)
    assert up - mid == pytest.approx(round(0.0096 * 5000 / 5) * 5)
    assert (le, lp) == ("2024-06-17", sp - 5.0)


def test_no_weekend_takes_the_long_put_on_the_short_expiry():
    w = m.week(date(2024, 6, 3))
    legs = m.build(w, _chain(5000.0, 11), _chain(5000.0, 14), 5000.0, {"no_weekend": True})
    assert legs[4][0] == "2024-06-14"


def test_an_unquoted_leg_leaves_the_week_unpriced():
    w = m.week(date(2024, 6, 3))
    short = _chain(5000.0, 11)
    legs = m.build(w, short, _chain(5000.0, 14), 5000.0, {})
    assert m.quotes_for(legs, {w["short"]: short, w["long"]: {}}) is None


# --------------------------------------------------------------------------- the replay on a store
SCHEMA = """CREATE TABLE intraday_chain_quotes (
    symbol TEXT NOT NULL, session TEXT NOT NULL, expiration TEXT NOT NULL, bar TEXT NOT NULL,
    strike REAL NOT NULL, right TEXT NOT NULL, bid REAL, ask REAL, delta REAL, iv REAL, underlying REAL,
    PRIMARY KEY (symbol, session, expiration, bar, strike, right))"""


def _write_store(path: Path, rows: list[tuple]) -> None:
    conn = sqlite3.connect(path)
    conn.execute(SCHEMA)
    conn.executemany("INSERT OR REPLACE INTO intraday_chain_quotes VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()


def _small_store(tmp_path, *, drift: float = 0.0, priced: bool = True):
    """One week's two expiries at every five-minute bar of its sessions, in two stores split by days
    out, with many rows of other expiries under the same sessions so a scan costs far more than a seek.
    Returns (plan, {part: path})."""
    w = m.week(date(2024, 6, 3))
    near, mid = [], []
    for session, bar in [(w["entry"], m.ENTRY_BAR), *m.marks(w)]:
        if not priced and (session, bar) != (w["entry"], m.ENTRY_BAR):
            continue
        frac = (m._minutes(bar) - m._minutes("09:30")) / 390
        elapsed = (date.fromisoformat(session) - date.fromisoformat(w["entry"])).days + frac
        spot = 5000.0 + drift * elapsed
        for e in (w["short"], w["long"], "2024-07-19", "2024-08-16"):
            days = (date.fromisoformat(e) - date.fromisoformat(session)).days - frac
            for (k, r), q in _chain(spot, days, width=30).items():
                row = (m.ROOT, session, e, bar, k, r, q["bid"], q["ask"], q["delta"], 0.2, spot)
                (near if m.store_for(session, e) == "near" else mid).append(row)
    paths = {"near": tmp_path / "near.db", "mid": tmp_path / "mid.db"}
    _write_store(paths["near"], near)
    _write_store(paths["mid"], mid)
    return [w], paths


def _run(plan, paths):
    conns = {k: IntradayChains.open(p) for k, p in paths.items()}
    try:
        with progress.Reporter("item118-test") as rep:
            store = m.Store(conns, plan)
            return m.trades(plan, store, rep, lambda _s: 0.05), store
    finally:
        for c in conns.values():
            c.close()


def test_a_quiet_market_closes_at_the_target_before_the_time_exit(tmp_path):
    plan, paths = _small_store(tmp_path)
    (arms, coverage), store = _run(plan, paths)
    (row,) = arms["placed"]
    assert row["how"] == "target"
    assert row["net"] >= m.TARGET * row["bp"]
    assert (row["exit"], row["bar"]) < ("2024-06-11", "15:45")
    assert set(row["fills"]) == set(m.FILLS)
    assert "no_weekend" in row["variants"] and "no_target" in row["variants"]
    assert coverage["placed"]["skipped"] == []
    assert store.fingerprint()["keys"] > 0


def test_a_rally_short_of_the_target_closes_at_the_time_exit(tmp_path):
    plan, paths = _small_store(tmp_path, drift=10.0)
    (arms, _), _ = _run(plan, paths)
    (row,) = arms["placed"]
    assert (row["how"], row["exit"], row["bar"]) == ("time", "2024-06-11", "15:45")
    assert row["net"] < m.TARGET * row["bp"]
    # The exit's spot comes from the read narrowed to the legs held, which keeps both rights at each.
    assert row["move"] == pytest.approx((5000 + 10 * (8 + 375 / 390)) / (5000 + 10 * 180 / 390) - 1, abs=1e-4)


def test_a_selloff_that_drops_the_far_call_from_the_store_is_still_priced(tmp_path):
    # Spot falls ten points a day, so by the second week the upper long call lies above every
    # strike the bar lists: it is sold at nothing rather than leaving the week unpriced.
    plan, paths = _small_store(tmp_path, drift=-10.0)
    (arms, coverage), _ = _run(plan, paths)
    assert len(arms["placed"]) == 1 and coverage["placed"]["skipped"] == []


def test_a_missing_long_leg_beyond_the_listed_strikes_is_worth_nothing_and_a_short_one_unpriced():
    legs = [("a", "C", 100.0, 1), ("a", "C", 110.0, -2), ("a", "C", 130.0, 1)]
    chain = {"a": {(100.0, "C"): {"bid": 5.0, "ask": 5.2}, (110.0, "C"): {"bid": 2.0, "ask": 2.1}}}
    qs = m.quotes_for(legs, chain, beyond=lambda e, r, k: k > 120)
    assert qs[2]["bid"] == 0.0 and qs[2].get("beyond")
    assert m.quotes_for(legs, chain, beyond=lambda e, r, k: False) is None
    short_missing = {"a": {(100.0, "C"): {"bid": 5.0, "ask": 5.2}, (130.0, "C"): {"bid": 0.1, "ask": 0.2}}}
    assert m.quotes_for(legs, short_missing, beyond=lambda e, r, k: True) is None


def test_a_week_no_later_bar_prices_is_skipped(tmp_path):
    plan, paths = _small_store(tmp_path, priced=False)
    (arms, coverage), _ = _run(plan, paths)
    assert arms["placed"] == []
    assert coverage["placed"]["skipped"] == ["2024-06-03"]


def test_the_study_does_not_go_quiet(tmp_path):
    plan, paths = _small_store(tmp_path)
    with StallGuard(limit=5 * STEP) as guard:
        _run(plan, paths)
    guard.assert_quiet()


# --------------------------------------------------------------------------- the edges the proof found
def test_a_long_expiry_on_an_early_close_is_not_entered():
    assert m.week(date(2029, 12, 10)) is None  # short Friday 12-21, long Monday 12-24 an early close


def test_each_later_session_marks_from_0935_to_the_last_bar_before_the_close():
    ms = m.marks(m.week(date(2024, 6, 3)))
    assert ("2024-06-04", "09:30") not in ms
    assert ms[ms.index(("2024-06-03", "15:55")) + 1] == ("2024-06-04", "09:35")
    assert len(ms) == 41 + 8 * 77  # entry day 12:35-15:55, then eight whole sessions


def test_weeks_end_with_the_last_short_expiry_inside_the_window():
    assert m.weeks("2024-06-03", "2024-06-13") == []
    assert [w["entry"] for w in m.weeks("2024-06-03", "2024-06-14")] == ["2024-06-03"]


def test_the_calls_sit_on_the_short_expiry():
    w = m.week(date(2024, 6, 3))
    legs = m.build(w, _chain(5000.0, 11), _chain(5000.0, 14), 5000.0, {})
    assert [e for e, *_ in legs[:4]] == [w["short"]] * 4


def _q(delta: float, bid: float = 1.0, ask: float = 1.2) -> dict:
    return {"bid": bid, "ask": ask, "delta": delta, "underlying": 5000.0}


def test_a_delta_tie_goes_further_from_spot_and_in_the_money_strikes_are_never_taken():
    chain = {(4990.0, "C"): _q(0.5), (5010.0, "C"): _q(0.75), (5020.0, "C"): _q(0.25)}
    assert m.nearest_delta(chain, "C", 0.5, 5000.0) == 5020.0
    puts = {(5010.0, "P"): _q(-0.5), (4990.0, "P"): _q(-0.75), (4980.0, "P"): _q(-0.25)}
    assert m.nearest_delta(puts, "P", 0.5, 5000.0) == 4980.0


def test_a_strike_tie_goes_lower_and_below_is_strict():
    chain = {(4990.0, "P"): _q(-0.4), (5010.0, "P"): _q(-0.6), (5000.0, "P"): _q(-0.5)}
    assert m.nearest_strike({k: v for k, v in chain.items() if k[0] != 5000.0}, "P", 5000.0) == 4990.0
    assert m.nearest_strike(chain, "P", 5010.0, below=5010.0) == 5000.0


def test_a_one_sided_or_crossed_quote_leaves_the_bar_unpriced():
    legs = [("a", "C", 100.0, 1), ("a", "C", 110.0, -2)]
    good = {"bid": 2.0, "ask": 2.1}
    for bad in ({"bid": None, "ask": 5.2}, {"bid": 5.3, "ask": 5.2}, {"bid": 0.0, "ask": 0.0}):
        chains = {"a": {(100.0, "C"): bad, (110.0, "C"): good}}
        assert m.quotes_for(legs, chains, beyond=lambda e, r, k: True) is None


def test_the_three_fills_open_dearer_than_mid_and_close_cheaper():
    legs = [("a", "C", 100.0, 1), ("a", "C", 110.0, -2), ("a", "C", 120.0, 1)]
    qs = [{"bid": 5.0, "ask": 5.4}, {"bid": 2.0, "ask": 2.2}, {"bid": 0.5, "ask": 0.7}]
    mid = m.held_mid(legs, qs) * 100
    assert m.fill(legs, qs, "mid", opening=True)[0] == pytest.approx(mid)
    for how in ("model", "working"):
        assert m.fill(legs, qs, how, opening=True)[0] > mid > m.fill(legs, qs, how, opening=False)[0]
    assert m.fill(legs, qs, "working", opening=True)[0] == pytest.approx(mid + 50 * (0.2 + 0.2 + 0.1))


def test_the_target_variants_close_at_their_own_targets(tmp_path):
    plan, paths = _small_store(tmp_path)
    (arms, _), _ = _run(plan, paths)
    (row,) = arms["placed"]
    assert 0.10 * row["bp"] <= row["variants"]["target_0.10"] < row["net"]
    assert row["variants"]["no_target"] != row["net"]


# --------------------------------------------------------------------------- the review's findings
def test_a_long_put_whose_whole_narrowed_read_is_empty_is_still_beyond():
    # The long expiry is read narrowed to the long put, so a put the band left behind empties the read.
    legs = [("a", "P", 4900.0, -1), ("b", "P", 4890.0, 1)]
    chains = {"a": {(4900.0, "P"): {"bid": 0.1, "ask": 0.2}}, "b": {}}
    qs = m.quotes_for(legs, chains, beyond=lambda e, r, k: True)
    assert qs is not None and qs[1].get("beyond")


def test_slippage_counts_each_contract_of_the_doubled_short():
    legs = [("a", "C", 100.0, 1), ("a", "C", 110.0, -2), ("a", "C", 120.0, 1)]
    qs = [{"bid": 5.0, "ask": 5.4}, {"bid": 2.0, "ask": 2.2}, {"bid": 0.5, "ask": 0.7}]
    slip = m.fees.slippage_dollars([qs[0], qs[1], qs[1], qs[2]], 1, m.COSTS, symbol=m.SYMBOL)
    mid = m.held_mid(legs, qs) * 100
    assert m.fill(legs, qs, "model", opening=True)[0] == pytest.approx(mid + slip)


def test_the_cost_beside_a_trade_holds_both_sides_fees(tmp_path, monkeypatch):
    monkeypatch.setattr(m.fees, "slippage_dollars", lambda *a, **k: 0.0)
    monkeypatch.setattr(m.fees, "ic_open_fee", lambda *a, **k: 1.0)
    monkeypatch.setattr(m.fees, "ic_close_fee", lambda *a, **k: 10.0)
    plan, paths = _small_store(tmp_path)
    (arms, _), _ = _run(plan, paths)
    (row,) = arms["placed"]
    assert row["cost"] == pytest.approx(11.0)


def test_the_delta_neighbours_are_flagged_a_plateau_or_a_lone_peak():
    variants = {"call_delta_0.34": 1.0, "call_delta_0.44": 9.0, "put_delta_0.35": 8.0, "put_delta_0.45": 8.0}
    rows = [{"date": "2024-06-03", "net": 10.0, "bp": 100.0, "financed": 0.0, "cost": 1.0, "how": "time",
             "move": 0.0, "fills": {}, "variants": variants}]  # fmt: skip
    got = m.report(rows)["neighbourhood"]
    assert (got["call"]["verdict"], got["put"]["verdict"]) == ("lone_peak", "plateau")


# --------------------------------------------------------------------------- the spot
def test_the_spot_is_the_expirys_parity_forward_the_stores_leaving_underlying_empty():
    # The full set's chain stores hold no underlying; the spot is F = K + C - P at the strike whose
    # call and put mids are closest, the suite's method for these stores. Here the closest pair's mids
    # (5000: 52 against 40.5) give a forward that neither its bids nor the other strike would.
    chain = {
        (5000.0, "C"): {"bid": 50.0, "ask": 54.0, "delta": 0.5},
        (5000.0, "P"): {"bid": 40.0, "ask": 41.0, "delta": -0.5},
        (5050.0, "C"): {"bid": 30.0, "ask": 31.0, "delta": 0.3},
        (5050.0, "P"): {"bid": 70.0, "ask": 71.0, "delta": -0.7},
        (5100.0, "C"): {"bid": 10.0, "ask": 11.0, "delta": 0.2},
    }
    assert m.spot_of(chain) == pytest.approx(5011.5)
    assert m.spot_of({(5100.0, "C"): chain[(5100.0, "C")]}) is None


def test_a_store_with_no_underlying_still_trades(tmp_path):
    plan, paths = _small_store(tmp_path)
    for p in paths.values():
        conn = sqlite3.connect(p)
        conn.execute("UPDATE intraday_chain_quotes SET underlying = NULL")
        conn.commit()
        conn.close()
    (arms, coverage), _ = _run(plan, paths)
    assert len(arms["placed"]) == 1 and coverage["placed"]["skipped"] == []
