"""Item 112's spread arm: item 78's `long3`, the 10-delta put with the 3-delta put below it bought.

The pick and money against item 78's own `spread_trade` are pinned to the cent beside this file
(`test_spread_matches_item78.py`). These cover the arm in the module: the long leg's pick and
refusals, the money adding up, the loop selling and marking both legs on the arm's own names,
settlement, and the read side's capital."""

from datetime import date, datetime

import pytest
from cherrypick.core import bs, fees
from cherrypick.core import ledgers as core_ledgers
from conftest import black_chain

from cherrypick.weeklyput import analytics, clock, db, engine, paper_loop, stream_request

ENTRY, EXPIRY = date(2026, 11, 6), date(2026, 11, 13)
YEARS = clock.years_to(ENTRY, EXPIRY)
EXP = EXPIRY.isoformat()


def at(day: date, hh: int, mm: int) -> datetime:
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=clock.ET)


def spy_chain(lo=560, hi=700):
    return black_chain(680.0, 0.16, YEARS, range(lo, hi + 1))


def spread(chain=None, **kw):
    return engine.plan_entry(chain=chain or spy_chain(), years=YEARS, fee_symbol="SPY", long_delta=0.03, **kw)


# --------------------------------------------------------------------------- the engine
def test_the_long_leg_is_the_three_delta_put_below_the_short():
    plan = spread()
    assert plan["ok"]
    naked = engine.plan_entry(chain=spy_chain(), years=YEARS, fee_symbol="SPY")
    assert plan["strike"] == naked["strike"]  # the short leg is item 69's put, untouched
    assert plan["long_strike"] < plan["strike"]
    assert abs(plan["long_delta"]) == pytest.approx(0.03, abs=0.005)
    puts = [
        p for p in engine.priced_puts(spy_chain(), plan["forward"], YEARS) if p["strike"] < plan["strike"]
    ]
    best = min(abs(abs(p["delta"]) - 0.03) for p in puts)
    assert abs(abs(plan["long_delta"]) - 0.03) == pytest.approx(best)


def test_the_spread_money_is_both_legs():
    plan = spread()
    q = plan["quantity"]
    assert plan["entry_value"] == pytest.approx(100 * q * (plan["mid"] - plan["long_mid"]))
    assert plan["entry_value"] > 0
    assert plan["entry_fees"] == pytest.approx(fees.ic_open_fee("SPY", q, legs=2, sell_legs=1, ndigits=4))
    legs = [{"bid": plan["bid"], "ask": plan["ask"]}, {"bid": plan["long_bid"], "ask": plan["long_ask"]}]
    assert plan["entry_slippage"] == pytest.approx(fees.slippage_dollars(legs, q, {}, symbol="SPY"))
    width = plan["strike"] - plan["long_strike"]
    assert plan["capital"] == pytest.approx(100 * q * width - plan["entry_value"])


def test_the_naked_put_carries_no_capital_and_no_long_leg():
    plan = engine.plan_entry(chain=spy_chain(), years=YEARS, fee_symbol="SPY")
    assert plan["capital"] is None and "long_strike" not in plan


def test_an_unbracketed_long_delta_is_refused():
    """The guard: a band that stops short of the 3-delta strike is refused, never filled with the
    nearest quoted put (break the bracket check in `pick_long` and this fails)."""
    short = spread()["strike"]
    clipped = [row for row in spy_chain() if row[0] >= short - 8]  # no put far enough out
    plan = spread(clipped)
    assert plan == {**plan, "ok": False, "reason": "long_not_bracketed"}


def test_a_spread_with_no_credit_is_refused(monkeypatch):
    """A long leg that costs as much as the short one pays leaves nothing to sell: refused, as item
    78 skipped it."""
    real = engine.pick_long

    def dear(*a, **kw):
        out = real(*a, **kw)
        return {**out, "leg": {**out["leg"], "mid": 99.0}}

    monkeypatch.setattr(engine, "pick_long", dear)
    assert spread() == {"ok": False, "reason": "no_credit", "forward": pytest.approx(680.0, abs=0.1)}


@pytest.mark.parametrize("bad", [0, 0.10, 0.2, -0.03])
def test_a_long_delta_outside_the_short_is_a_config_error(bad):
    with pytest.raises(ValueError):
        paper_loop.long_delta({"arm": "spread-long3", "long_delta": bad})


@pytest.mark.parametrize("style", [engine.CASH, engine.PHYSICAL])
@pytest.mark.parametrize("where", ["above", "between", "below"])
def test_a_spread_settles_on_both_legs_and_adds_up(style, where):
    plan = spread()
    hi, lo = plan["strike"], plan["long_strike"]
    price = {"above": hi + 5, "between": (hi + lo) / 2, "below": lo - 5}[where]
    res = engine.settle(plan, price, style)
    owed = bs.intrinsic(price, hi, "P") - bs.intrinsic(price, lo, "P")
    assert res["exit_value"] == pytest.approx(-100 * owed)
    assert res["gross_pnl"] == pytest.approx(plan["entry_value"] + res["exit_value"])
    assert res["net_pnl"] == pytest.approx(
        res["gross_pnl"] - res["fees"] - res["settlement"] - res["slippage"], abs=1e-6
    )
    itm = [k for k in (hi, lo) if bs.intrinsic(price, k, "P") > 0]
    assert res["settlement"] == pytest.approx(
        sum(engine.settlement_fee(style, k, price, 1) for k in itm), abs=1e-6
    )
    if where == "below":  # the defined risk: the whole width less the credit, before costs
        assert res["gross_pnl"] == pytest.approx(-plan["capital"])
    assert res["exit_reason"] == (
        "expired" if where == "above" else "settled" if style == engine.CASH else "assigned"
    )


# --------------------------------------------------------------------------- the loop
@pytest.fixture
def spread_config(config):
    return {
        **config,
        "arms": {
            "unhedged": {"enabled": True},
            "spread-long3": {"enabled": True, "long_delta": 0.03, "names": ["SPY"]},
        },
    }


@pytest.fixture
def conn(tmp_path):
    return db.connect(str(tmp_path / "ledger.db"))


@pytest.fixture
def stocked(cache):
    cache.last("SPX", 6800.0).last("SPY", 680.0)
    cache.chain("SPX", EXP, "SPXW", black_chain(6800.0, 0.16, YEARS, range(6000, 7001, 5)))
    cache.chain("SPY", EXP, "SPY", spy_chain())
    return cache


def tick(config, conn, cache, when):
    return paper_loop.run_once(config, conn, cache_path=cache.path, when=when)


def test_the_spread_arm_sells_only_its_own_names(spread_config, conn, stocked):
    out = tick(spread_config, conn, stocked, at(ENTRY, 15, 46))
    assert out["entries"] == {
        "unhedged:SPX": "entered",
        "unhedged:SPY": "entered",
        "spread-long3:SPY": "entered",
    }
    assert db.entry(conn, "spread-long3", "SPX", EXP) is None  # never even pending
    sp = db.position(conn, f"spread-long3:SPY:{EXP}")
    naked = db.position(conn, f"unhedged:SPY:{EXP}")
    assert sp["strike"] == naked["strike"]  # the same short put
    assert sp["long_strike"] < sp["strike"] and sp["long_streamer_symbol"].startswith(".SPY")
    assert sp["capital"] == pytest.approx(100 * (sp["strike"] - sp["long_strike"]) - sp["entry_value"])
    assert naked["long_strike"] is None and naked["capital"] is None


def test_both_legs_are_requested_and_marked(spread_config, conn, stocked):
    tick(spread_config, conn, stocked, at(ENTRY, 15, 46))
    sp = db.position(conn, f"spread-long3:SPY:{EXP}")
    assert {sp["streamer_symbol"], sp["long_streamer_symbol"]} <= set(db.open_streamer_symbols(conn))
    paper_loop.run_marks(spread_config, conn, cache_path=stocked.path, when=at(ENTRY, 15, 50), force=True)
    m = db.marks(conn, sp["position_id"])[-1]
    assert m["usable"] == 1 and m["long_mid"] is not None
    assert m["mark_value"] == pytest.approx(-100 * (m["mid"] - m["long_mid"]))


def test_a_spread_with_one_stale_leg_is_not_marked(spread_config, conn, stocked):
    tick(spread_config, conn, stocked, at(ENTRY, 15, 46))
    sp = db.position(conn, f"spread-long3:SPY:{EXP}")
    stocked.quote(sp["long_streamer_symbol"], 0.10, 0.12, age=10_000)
    paper_loop.run_marks(spread_config, conn, cache_path=stocked.path, when=at(ENTRY, 15, 50), force=True)
    m = db.marks(conn, sp["position_id"])[-1]
    assert m["usable"] == 0 and m["refusal"] == "no_fresh_quote" and m["mark_value"] is None


def test_the_spread_settles_on_the_posted_close_and_reads_its_capital(spread_config, conn, stocked):
    tick(spread_config, conn, stocked, at(ENTRY, 15, 46))
    sp = db.position(conn, f"spread-long3:SPY:{EXP}")
    price = (sp["strike"] + sp["long_strike"]) / 2  # between the strikes
    # Monday: the expiry's close arrives as the next session's prior close.
    stocked.summary("SPY", "2026-11-16", prev_day_close=price)
    stocked.summary("SPX", "2026-11-16", prev_day_close=6900.0)
    tick(spread_config, conn, stocked, at(date(2026, 11, 16), 9, 31))
    done = db.position(conn, sp["position_id"])
    assert done["status"] == "closed" and done["exit_reason"] == "assigned"
    assert done["exit_value"] == pytest.approx(-100 * (sp["strike"] - price))

    trade = next(t for t in core_ledgers.READERS["weeklyput_put"](conn) if t["arm"] == "spread-long3")
    assert trade["capital"] == pytest.approx(sp["capital"], abs=0.01)
    naked = next(t for t in core_ledgers.READERS["weeklyput_put"](conn) if t["arm"] == "unhedged")
    assert naked["capital"] == pytest.approx(naked_strike(conn, naked["symbol"]) * 100)

    cyc = next(c for c in analytics.cycles(conn, "spread-long3"))
    assert cyc["finished"]
    assert cyc["cycle_net_on_capital"] == pytest.approx(done["net_pnl"] / sp["capital"], abs=1e-6)
    assert analytics.summary(conn, "spread-long3")["arms"]["spread-long3"][
        "mean_on_capital"
    ] == pytest.approx(cyc["cycle_net_on_capital"])


def naked_strike(conn, symbol):
    return db.position(conn, f"unhedged:{symbol}:{EXP}")["strike"]


def test_the_stream_request_asks_for_both_legs_of_an_open_spread(spread_config, conn, stocked, tmp_path):
    tick(spread_config, conn, stocked, at(ENTRY, 15, 46))
    sp = db.position(conn, f"spread-long3:SPY:{EXP}")
    legs = {r[0] for r in conn.execute(db.OPEN_LEGS_SQL)}
    assert {sp["streamer_symbol"], sp["long_streamer_symbol"]} <= legs
    assert None not in legs  # the naked puts' null long legs never reach the request
    assert stream_request.names(spread_config).keys() == {"SPX", "SPY"}


def test_an_arms_first_entry_records_its_boundary(spread_config, conn, stocked):
    """The guard: a new arm's record starts at its own break row, so no reader pools it with another
    arm's (remove the write in `enter_one` and this fails)."""
    tick(spread_config, conn, stocked, at(ENTRY, 15, 46))
    keys = {(b["break_date"], b["key"]) for b in db.measurement_breaks(conn)}
    assert (ENTRY.isoformat(), "arm_added:spread-long3") in keys
    row = next(b for b in db.measurement_breaks(conn) if b["key"] == "arm_added:spread-long3")
    assert '"names": ["SPY"]' in row["new_value"] and '"long_delta": 0.03' in row["new_value"]
    # Not again on a later cycle: only the first position opens the record.
    before = len(db.measurement_breaks(conn))
    paper_loop.enter_one(
        spread_config, conn, "spread-long3", "SPY", cycle=EXPIRY, day=ENTRY, cache_path=stocked.path
    )
    assert len(db.measurement_breaks(conn)) == before


def test_a_bad_arm_is_refused_alone(spread_config, conn, stocked):
    bad = {
        **spread_config,
        "arms": {**spread_config["arms"], "spread-long3": {"long_delta": 0.03, "names": ["SPQ"]}},
    }
    out = tick(bad, conn, stocked, at(ENTRY, 15, 46))
    assert out["entries"] == {"unhedged:SPX": "entered", "unhedged:SPY": "entered"}
    refused = conn.execute(
        "SELECT reason, detail FROM weeklyput_decisions WHERE arm = 'spread-long3'"
    ).fetchone()
    assert refused["reason"] == "config_error" and "SPQ" in refused["detail"]
    assert paper_loop.run_status(bad, conn, cache_path=stocked.path)["names"] == ["SPX", "SPY"]


@pytest.mark.parametrize("block", [{"long_delta": [0.03]}, {"long_delta": 0.03, "names": 5}])
def test_a_bad_arm_of_the_wrong_type_is_refused_alone(spread_config, conn, stocked, block):
    bad = {**spread_config, "arms": {**spread_config["arms"], "spread-long3": block}}
    out = tick(bad, conn, stocked, at(ENTRY, 15, 46))
    assert set(out["entries"]) == {"unhedged:SPX", "unhedged:SPY"}
    assert paper_loop.run_status(bad, conn, cache_path=stocked.path)["names"] == ["SPX", "SPY"]


def test_a_boundary_lost_to_a_crash_is_written_on_the_next_tick(spread_config, conn, stocked):
    tick(spread_config, conn, stocked, at(ENTRY, 15, 46))
    conn.execute("DELETE FROM measurement_breaks WHERE key = 'arm_added:spread-long3'")  # the crash
    conn.commit()
    tick(spread_config, conn, stocked, at(ENTRY, 15, 47))
    assert "arm_added:spread-long3" in {b["key"] for b in db.measurement_breaks(conn)}


def test_config_check_names_a_bad_arm(spread_config):
    paper_loop.config_steps(spread_config)  # the shipped shape loads
    bad = {**spread_config, "arms": {"spread-long3": {"long_delta": 0.03, "names": ["QQQ"]}}}
    with pytest.raises(ValueError, match="not configured names"):
        paper_loop.config_steps(bad)
