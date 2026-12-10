"""The short-leg roll (#1980): an arm with a far leg and `exit.roll` keeps its long when the roll's
trigger fires, buys the near legs back and sells new ones, closing the cycle's row and opening a
successor row with the long carried at its mid."""

from __future__ import annotations

import copy
import json
from datetime import date

import pytest
from market import rows

from cherrypick.automations import arms, engine, pricing, snapshot
from cherrypick.automations.model import Entry

MON = "2026-11-16"
DEC, JAN, FEB, MAR = "2026-12-18", "2027-01-15", "2027-02-19", "2027-03-19"
FAR = "2027-06-17"
LISTED = (DEC, JAN, FEB, MAR, FAR)

ROLLING = {
    "name": "roll",
    "symbol": "SPY",
    "expiry": {"kind": "between", "min": 25, "max": 60, "prefer": "first"},
    "far_expiry": {"kind": "between", "min": 150, "max": 240, "prefer": "first"},
    "entry": {"kind": "time", "at": "10:00", "window": 5},
    "weekdays": [0, 1, 2, 3, 4],
    "legs": [
        {"name": "L1", "action": "BTO", "qty": 1, "side": "call", "expiry": "far",
         "strike": {"rule": "delta", "target": 0.75, "match": "nearest"}},
        {"name": "L2", "action": "STO", "qty": 1, "side": "call",
         "strike": {"rule": "delta", "target": 0.30, "match": "nearest"}},
    ],
    "size": {"contracts": 1},
    "limits": {"max_open": 1, "per_day": 1},
    "exit": {
        "close_at_dte": 21,
        "close_before_expiry_min": 60,
        "stop_debit_pct": 25,
        "roll": {"on": ["dte", "time"], "far_min_dte": 60},
    },
}  # fmt: skip


def rolling(**changes) -> dict:
    a = copy.deepcopy(ROLLING)
    a.update(changes)
    return a


def loaded(arm: dict) -> dict:
    arm = copy.deepcopy(arm)
    return arms.load_arms({arm["name"]: arm})[arm["name"]]


def market(session: str, *, minute=600, spot=600.0, vol=0.18, drop=(), close_minute=None):
    """SPY's chains on `session`: every listed expiry still to run, each priced to its own days."""
    day = date.fromisoformat(session)
    quotes = {}
    for e in LISTED:
        days = (date.fromisoformat(e) - day).days
        if days < 0 or e in drop:
            continue
        quotes[e] = rows(spot, max(days, 0.25) / 365.0, vol, step=1.0, width=120.0, half_spread=0.05)
    kw = {} if close_minute is None else {"close_minute": close_minute}
    return snapshot.build(
        session=session,
        minute=minute,
        symbol="SPY",
        spot=spot,
        prev_close=spot,
        day_open=spot,
        quotes=quotes,
        trail=[(570, spot), (minute, spot)],
        closes=[spot] * 30,
        **kw,
    )


def entered(arm=None):
    a = loaded(arm or ROLLING)
    d = engine.decide(a, market(MON))
    assert d.enter, d.checks
    e = Entry.from_dict(json.loads(json.dumps(d.entry.to_dict())))
    return a, engine.Position(e, a)


def mid(q):
    return (q["bid"] + q["ask"]) / 2


# --- the check ---------------------------------------------------------------------------------------------
def test_a_roll_rule_on_an_arm_with_a_far_leg_is_well_formed():
    assert arms.validate(ROLLING) == []


@pytest.mark.parametrize(
    "roll,word",
    [
        ({"on": ["dte"], "far_min_dte": 60, "extra": 1}, "exit.roll: unknown key 'extra'"),
        ({"on": ["stop"], "far_min_dte": 60}, "exit.roll.on"),
        ({"on": [], "far_min_dte": 60}, "exit.roll.on"),
        ({"on": "dte", "far_min_dte": 60}, "exit.roll.on"),
        ({"on": ["dte"]}, "exit.roll.far_min_dte"),
        ({"on": ["dte"], "far_min_dte": -1}, "exit.roll.far_min_dte"),
        ({"on": ["dte"], "far_min_dte": 1.5}, "exit.roll.far_min_dte"),
        ({"on": ["dte"], "far_min_dte": True}, "exit.roll.far_min_dte"),
        ("dte", "exit.roll:"),
    ],
)
def test_the_check_names_what_a_roll_rule_needs(roll, word):
    a = rolling()
    a["exit"]["roll"] = roll
    assert any(word in p for p in arms.validate(a)), arms.validate(a)


def test_a_roll_trigger_needs_its_own_exit():
    a = rolling()
    a["exit"].pop("close_at_dte")
    assert any("exit.roll.on: 'dte'" in p for p in arms.validate(a)), arms.validate(a)


@pytest.mark.parametrize("rule", [
    {"rule": "opening_range", "minutes": 30, "level": "high"},
    {"rule": "prev_close", "points": 5},
    {"rule": "entry_level"},
    {"rule": "max_abs_gex", "strikes": 10},
])  # fmt: skip
def test_a_rolled_leg_is_placed_only_by_a_rule_both_paths_can_read(rule):
    a = rolling()
    a["legs"][1]["strike"] = rule
    assert any("a rolled leg is placed by one of" in p for p in arms.validate(a)), arms.validate(a)
    a["legs"][1]["strike"] = {"rule": "spot", "points": 10, "match": "nearest"}
    assert arms.validate(a) == []


def test_a_roll_needs_a_far_leg_and_one_position_at_a_time():
    one = rolling(far_expiry=None)
    one.pop("far_expiry")
    one["legs"][0].pop("expiry")
    assert any("exit.roll: needs a leg on the far expiry" in p for p in arms.validate(one))
    two = rolling(limits={"max_open": 2, "per_day": 1})
    assert any("exit.roll: needs limits.max_open 1" in p for p in arms.validate(two))


# --- the engine --------------------------------------------------------------------------------------------
def test_a_due_roll_keeps_the_long_and_sells_a_new_short_by_its_own_rules():
    a, pos = entered()
    long0 = pos.entry.legs[0]
    assert pos.entry.expiry == DEC and long0.expiry == FAR
    s = market("2026-11-30")
    sig = engine.manage(pos, s)
    assert sig == ("dte", 18)
    step = engine.exit_step(pos, sig, s)
    assert step[0] == "roll", step
    trade, nxt = step[1], step[2]
    assert trade["exit_kind"] == "roll" and trade["exit_session"] == "2026-11-30"
    assert nxt.expiry == JAN and nxt.session == "2026-11-30" and nxt.quantity == pos.entry.quantity
    assert nxt.legs[0] == long0  # the long's strike and expiry carried
    short = nxt.legs[1]
    assert short.expiry is None and short.side == -1 and short.right == "C"
    chain = s.chains[JAN]
    want = min(
        (r for r in chain.rows if r["right"] == "C"), key=lambda r: (abs(r["delta"] - 0.30), r["strike"])
    )["strike"]
    assert short.strike == want


def test_a_cycles_money_adds_up_and_the_long_is_charged_only_at_its_open_and_close():
    a, pos = entered()
    s1 = market("2026-11-30", spot=604.0)
    _, t1, e2 = engine.exit_step(pos, engine.manage(pos, s1), s1)
    pos2 = engine.Position(e2, {"name": a["name"], "symbol": "SPY", "exit": pos.exit_rules})
    s2 = market("2026-12-28", spot=598.0)
    sig = engine.manage(pos2, s2)
    assert sig[0] == "dte"
    _, t2, e3 = engine.exit_step(pos2, sig, s2)
    pos3 = engine.Position(e3, {"name": a["name"], "symbol": "SPY", "exit": pos.exit_rules})
    s3 = market("2027-01-29", spot=610.0)
    t3 = engine.close_position(pos3, "stop", s3)

    for t in (t1, t2, t3):
        for k in pricing.KINDS:
            assert t["net"][k] == pytest.approx(t["gross"] - t["fees"] - t["settlement"] - t["slippage"][k])

    # The far leg's value at each roll is carried: the chain's gross is the long bought at its first
    # mid and sold at the last, plus each short's sale and buyback, at the mids.
    long0, short1 = pos.entry.legs
    short2, short3 = e2.legs[1], e3.legs[1]
    q = lambda s, e, leg: mid(s.chains[e].get(leg.strike, leg.right))  # noqa: E731
    s0 = market(MON)
    cash = (
        -q(s0, FAR, long0)
        + q(s0, DEC, short1) - q(s1, DEC, short1)
        + q(s1, JAN, short2) - q(s2, JAN, short2)
        + q(s2, FEB, short3) - q(s3, FEB, short3)
        + q(s3, FAR, long0)
    )  # fmt: skip
    assert t1["gross"] + t2["gross"] + t3["gross"] == pytest.approx(cash * 100, abs=0.03)

    # Fees and slippage: the roll's close charges the near leg only, the successor's entry the new near
    # leg only, so the long is charged at its real open (cycle 1) and its real close (cycle 3) alone.
    near = lambda legs: [g for g in legs if g.expiry is None]  # noqa: E731
    assert t1["fees"] == pytest.approx(
        pos.entry.fees_open + pricing.close_fee("SPY", 1, near(pos.entry.legs))
    )
    assert e2.fees_open == pytest.approx(pricing.open_fee("SPY", 1, near(e2.legs)))
    for k in pricing.KINDS:
        buyback = pricing.slippage(k, [(s1.chains[DEC].get(short1.strike, "C"), 1)], 1, "SPY")
        assert t1["slippage"][k] == pytest.approx(round(pos.entry.slippage[k] + buyback, 2))
        sale = pricing.slippage(k, [(s1.chains[JAN].get(short2.strike, "C"), -1)], 1, "SPY")
        assert e2.slippage[k] == pytest.approx(sale)


def test_the_successor_is_a_position_of_its_own():
    a, pos = entered()
    s = market("2026-11-30", spot=604.0)
    _, _, nxt = engine.exit_step(pos, engine.manage(pos, s), s)
    profit, loss = pricing.payoff_extremes(nxt.legs, nxt.prices["mid"])
    assert (nxt.max_profit, nxt.max_loss) == (profit, loss)
    assert nxt.prices["mid"] == pytest.approx(
        mid(s.chains[JAN].get(nxt.legs[1].strike, "C")) - mid(s.chains[FAR].get(nxt.legs[0].strike, "C")),
        abs=1e-4,
    )
    # The stop measures this cycle: a 25% loss of the successor's own debit, not the first one's.
    pos2 = engine.Position(nxt, {"name": a["name"], "symbol": "SPY", "exit": pos.exit_rules})
    assert engine.manage(pos2, market("2026-12-01", spot=604.0)) is None
    sig = engine.manage(pos2, market("2026-12-01", spot=560.0))
    assert sig is not None and sig[0] == "stop"
    assert engine.exit_step(pos2, sig, market("2026-12-01", spot=560.0)) == ("close", "stop")


def test_an_exit_the_roll_does_not_name_closes_the_whole_position():
    a, pos = entered()
    assert engine.exit_step(pos, ("stop", 1.0), market("2026-11-30")) == ("close", "stop")
    only_time = rolling()
    only_time["exit"]["roll"]["on"] = ["time"]
    a, pos = entered(only_time)
    assert engine.exit_step(pos, ("dte", 21), market("2026-11-30")) == ("close", "dte")


def test_a_long_at_its_floor_closes_whole_with_the_triggers_kind():
    floor = rolling()
    floor["exit"]["roll"]["far_min_dte"] = 199  # FAR is 199 days from 2026-11-30
    a, pos = entered(floor)
    assert engine.exit_step(pos, ("dte", 21), market("2026-11-30")) == ("close", "dte")
    floor["exit"]["roll"]["far_min_dte"] = 198
    a, pos = entered(floor)
    assert engine.exit_step(pos, ("dte", 21), market("2026-11-30"))[0] == "roll"


@pytest.mark.parametrize(
    "session,kw,why",
    [
        ("2026-11-30", {"drop": (JAN, FEB, MAR)}, "no_expiry"),
        ("2026-11-27", {}, "half_day"),  # the day after Thanksgiving closes early
        (MON, {}, "entry_session"),
    ],
)
def test_a_roll_that_cannot_be_made_waits_and_says_why(session, kw, why):
    a, pos = entered()
    s = market(session, **kw)
    assert engine.exit_step(pos, ("dte", 21), s) == ("wait", why)


def test_a_strike_not_placed_or_a_leg_unpriced_waits():
    a, pos = entered()
    s = market("2026-11-30")
    s.chains[JAN] = engine.Chain(JAN, [r for r in s.chains[JAN].rows if r["right"] == "P"])
    assert engine.exit_step(pos, ("dte", 21), s) == ("wait", "strike:L2")
    s = market("2026-11-30")
    for r in s.chains[FAR].rows:
        r["ask"] = None
    assert engine.exit_step(pos, ("dte", 21), s) == ("wait", "unpriced")


def test_on_the_near_expirys_last_minutes_a_failed_roll_closes_whole_as_time():
    a, pos = entered()
    s = market(DEC, minute=954, drop=(JAN, FEB, MAR))
    assert engine.exit_step(pos, ("time", 954), s) == ("wait", "no_expiry")
    s = market(DEC, minute=955, drop=(JAN, FEB, MAR))
    assert engine.exit_step(pos, ("time", 955), s) == ("close", "time")
    s = market(DEC, minute=959)  # one tick at 15:59 still rolls
    assert engine.exit_step(pos, ("time", 959), s)[0] == "roll"


def test_the_new_expiry_is_never_already_due():
    near = rolling()
    near["expiry"] = {"kind": "between", "min": 1, "max": 90, "prefer": "first"}
    near["exit"]["close_at_dte"] = 30
    a, pos = entered(near)
    assert pos.entry.expiry == DEC
    # On 2026-12-17 the first listed after DEC is JAN, 29 days out: due under close_at_dte 30, so FEB.
    step = engine.exit_step(pos, ("dte", 1), market("2026-12-17"))
    assert step[0] == "roll" and step[2].expiry == FEB


def test_a_position_rolls_by_the_rules_it_was_entered_under():
    a, pos = entered()
    a["legs"][1]["strike"]["target"] = 0.10
    a["expiry"]["min"] = 50
    s = market("2026-11-30")
    _, _, nxt = engine.exit_step(pos, ("dte", 21), s)
    assert nxt.expiry == JAN  # 46 days: the edited rule (50 at least) would name FEB
    assert abs(s.chains[JAN].get(nxt.legs[1].strike, "C")["delta"] - 0.30) < 0.05


def test_an_arm_without_a_roll_closes_as_it_did():
    plain = rolling()
    plain["exit"].pop("roll")
    a, pos = entered(plain)
    assert "roll" not in pos.exit_rules
    assert engine.exit_step(pos, ("dte", 21), market("2026-11-30")) == ("close", "dte")


# --- the two paths -----------------------------------------------------------------------------------------
EOD = dict(ROLLING, entry={"kind": "time", "at": "15:50", "window": 15})
SESSIONS = {MON: 600.0, "2026-11-30": 604.0, "2026-12-28": 597.0}
PRIOR = [600.0] * 40


def _years(session: str, e: str) -> float:
    return max((date.fromisoformat(e) - date.fromisoformat(session)).days, 0.25) / 365.0


def _rows_on(session: str, e: str, spot: float) -> list[dict]:
    return rows(spot, _years(session, e), 0.18, step=1.0, width=120.0, half_spread=0.05)


def _listed(session: str) -> list[str]:
    return [e for e in LISTED if e >= session]


def _driver_book(arm: dict):
    from cachebuilder import sessions_before

    from cherrypick.automations import driver, history

    bars = [{"session": d, "open": c, "high": c, "low": c, "close": c}
            for d, c in zip(sessions_before(MON, len(PRIOR)), PRIOR, strict=True)]  # fmt: skip
    bars += [{"session": d, "open": s, "high": s, "low": s, "close": s} for d, s in SESSIONS.items()]
    chains = {d: {e: _rows_on(d, e, s) for e in _listed(d)} for d, s in SESSIONS.items()}
    h = history.DailyChainHistory("SPY", bars, lambda d: chains.get(d, {}))
    return driver.run({arm["name"]: arm}, h, list(SESSIONS), events=None, vix_daily={}, costs={})


def _paper_world(tmp_path, arm: dict):
    from datetime import datetime

    from cachebuilder import CacheBuilder
    from cherrypick.core.clock import ET

    from cherrypick.automations import config as config_mod
    from cherrypick.automations import db, paper_loop

    cache = CacheBuilder(tmp_path / "cache.db")
    config = {"defaults": {}, "arms": {n: {"enabled": False} for n in arms.ARMS}}
    config["arms"][arm["name"]] = arm
    loaded_arms = config_mod.load_arms(config)
    conn = db.connect(str(tmp_path / "paper.db"))

    def tick(session: str, *, minute: int = 959, listed: list[str] | None = None):
        spot = SESSIONS[session]
        listed = _listed(session) if listed is None else listed
        cache.last("SPY", spot)
        cache.history("SPY", session, PRIOR)
        cache.summary("SPY", session, day_open=spot)
        cache.listed("SPY", listed)
        for e in listed:
            cache.chain("SPY", e, "SPY", spot, _years(session, e), vol=0.18, step=1.0, width=120.0,
                        half_spread=0.05)  # fmt: skip
        y, m, d = (int(x) for x in session.split("-"))
        return paper_loop.run_once(config, loaded_arms, conn, cache_path=cache.path,
                                   when=datetime(y, m, d, minute // 60, minute % 60, tzinfo=ET), evts=None,
                                   replay_to=tmp_path / "replay")  # fmt: skip

    tick.config, tick.arms, tick.cache = config, loaded_arms, cache
    return conn, tick


def test_the_driver_and_the_paper_loop_roll_alike(tmp_path):
    from cherrypick.automations import db

    arm = copy.deepcopy(EOD)
    book = _driver_book(loaded(arm))
    conn, tick = _paper_world(tmp_path, arm)
    for s in SESSIONS:
        tick(s)
    paper = sorted(db.positions(conn), key=lambda p: p["entry_session"])
    cycles = sorted(book.trades, key=lambda t: t["session"])
    assert [t["exit_kind"] for t in cycles] == ["roll", "roll"] and len(book.open) == 1
    assert [p["exit_reason"] for p in paper] == ["roll", "roll", None]
    assert [p["entry_session"] for p in paper] == list(SESSIONS)
    for t, p in zip(cycles, paper, strict=False):
        assert t["exit_session"] == p["exit_session"]
        assert t["legs"] == [{k: v for k, v in g.items()} for g in json.loads(p["entry_json"])["legs"]]
        assert t["gross"] == p["gross_pnl"] and t["fees"] == p["fees"]
        assert t["slippage"]["verdict"] == p["slippage"] and t["net"]["verdict"] == p["net_pnl"]
    held = book.open[0].entry
    assert held.to_dict()["legs"] == json.loads(paper[-1]["entry_json"])["legs"]
    assert held.prices == json.loads(paper[-1]["entry_json"])["prices"]
    assert book.entries[arm["name"]] == list(SESSIONS)


def test_a_manual_close_closes_a_rolling_position_whole(tmp_path):
    from cherrypick.automations import db

    conn, tick = _paper_world(tmp_path, copy.deepcopy(EOD))
    tick(MON)
    (first,) = db.positions(conn)
    db.set_close_request(conn, first["position_id"], "2026-11-30T09:00:00-05:00")
    conn.commit()
    tick("2026-11-30")  # the session the roll is due
    done = db.position(conn, first["position_id"])
    assert done["status"] == "closed" and done["exit_reason"] == "manual"
    assert {g["status"] for g in db.legs(conn, done["position_id"])} == {"closed"}
    # No successor: the arm, its slot free, enters afresh in its own window, by its own decision.
    assert all(p["rolled_from"] is None for p in db.positions(conn))
    rolls = conn.execute(
        "SELECT * FROM automations_decisions WHERE mode = 'roll' AND accepted = 1"
    ).fetchall()
    assert rolls == []


def test_the_paper_ledger_records_the_chain(tmp_path):
    from cherrypick.automations import db

    arm = copy.deepcopy(EOD)
    conn, tick = _paper_world(tmp_path, arm)
    for s in SESSIONS:
        tick(s)
    first, second, third = sorted(db.positions(conn), key=lambda p: p["entry_session"])
    assert first["rolled_from"] is None
    assert second["rolled_from"] == first["position_id"] and third["rolled_from"] == second["position_id"]
    assert second["position_id"] == "roll:2026-11-30" and third["status"] == "open"
    for p in (first, second):
        assert p["status"] == "closed" and p["exit_reason"] == "roll"
        assert round(p["entry_value"] + p["exit_value"], 2) == p["gross_pnl"]
        assert p["net_pnl"] == round(p["gross_pnl"] - p["fees"] - p["settlement"] - p["slippage"], 2)
        assert {g["status"] for g in db.legs(conn, p["position_id"])} == {"closed"}
    legs = db.legs(conn, third["position_id"])
    assert [g["expiration"] for g in legs] == [FAR, None]
    assert all(g["streamer_symbol"] and g["status"] == "open" for g in legs)
    assert legs[0]["strike"] == db.legs(conn, first["position_id"])[0]["strike"]  # the long carried
    # Decisions: one roll row per roll made; the roll writes no session row of its own.
    rolls = conn.execute(
        "SELECT * FROM automations_decisions WHERE mode = 'roll' AND accepted = 1 ORDER BY trade_date"
    ).fetchall()
    assert [r["trade_date"] for r in rolls] == ["2026-11-30", "2026-12-28"]
    assert {e["outcome"] for e in db.entries(conn) if e["entry_session"] != MON} == {"missed"}
    # The boundary is journaled once, on the first entry under the rule.
    breaks = [b for b in db.measurement_breaks(conn) if b["key"].startswith("short_leg_roll:")]
    assert [(b["key"], b["break_date"]) for b in breaks] == [("short_leg_roll:roll", MON)]


def test_the_ledger_keeps_the_rules_a_paper_position_rolls_by(tmp_path):
    from cherrypick.automations import db, paper_loop

    conn, tick = _paper_world(tmp_path, copy.deepcopy(EOD))
    tick(MON)
    (pos,) = db.open_positions(conn)
    kept = json.loads(pos["exit_json"])["roll"]
    assert kept["expiry"] == EOD["expiry"] and [g["name"] for g in kept["legs"]] == ["L1", "L2"]
    assert paper_loop._position(pos).exit_rules["roll"] == kept


def test_the_stream_request_asks_for_the_rolls_chain_while_it_can_fire(tmp_path):
    from datetime import datetime

    from cherrypick.core.clock import ET

    from cherrypick.automations import db, stream_request

    conn, tick = _paper_world(tmp_path, copy.deepcopy(EOD))
    tick(MON)

    def want(session, hh, mm):
        tick.cache.listed("SPY", _listed(session))
        y, m, d = (int(x) for x in session.split("-"))
        when = datetime(y, m, d, hh, mm, tzinfo=ET)
        return stream_request.wanted(tick.config, tick.arms, conn, tick.cache.path, when)

    quiet = want("2026-11-20", 10, 0)  # DEC is 28 days out: no roll due, the held legs' expiries only
    assert quiet["expirations"]["SPY"] == [DEC, FAR] and "SPY" not in quiet["window_hints"]
    due = want("2026-11-30", 10, 0)  # 18 days out: the roll is due, and asks for JAN, its window, Greeks
    assert due["expirations"]["SPY"] == [DEC, JAN, FAR]
    assert due["window_hints"]["SPY"] and "Greeks" in due["window_events"]["SPY"]
    # Over budget the roll's expiry and window are kept, as a held one is.
    narrowed, dropped = stream_request.shed(due, db.open_expirations(conn))
    assert narrowed["expirations"]["SPY"] == [DEC, JAN, FAR] and dropped == {}
    assert narrowed["window_hints"]["SPY"] == due["window_hints"]["SPY"]


def test_a_rolling_position_counts_as_open_on_its_near_expiry_session(tmp_path):
    from cherrypick.automations import feed

    conn, tick = _paper_world(tmp_path, copy.deepcopy(EOD))
    tick(MON)
    assert [p.arm for p in feed.open_positions(conn, date.fromisoformat(DEC))] == ["roll"]
    conn.execute("UPDATE automations_positions SET exit_json = '{}'")
    assert feed.open_positions(conn, date.fromisoformat(DEC)) == []


def test_a_short_deep_in_the_money_beyond_the_band_rolls_on_its_expiry_day_at_intrinsic():
    a, pos = entered()
    k = pos.entry.legs[1].strike
    s = market(DEC, minute=900, spot=k + 40.0)
    s.chains[DEC] = engine.Chain(DEC, [r for r in s.chains[DEC].rows if r["strike"] > k + 5])
    for right in "CP":  # hours from expiry the band's edge carries no time value
        edge = min((r for r in s.chains[DEC].rows if r["right"] == right), key=lambda r: r["strike"])
        v = max(s.spot - edge["strike"], 0.0) if right == "C" else max(edge["strike"] - s.spot, 0.0)
        edge["bid"], edge["ask"] = v, v + 0.02
    step = engine.exit_step(pos, ("time", 900), s)
    assert step[0] == "roll", step
    assert step[1]["estimated"] is True
    far = s.chains[FAR].get(pos.entry.legs[0].strike, "C")
    assert step[1]["exit_mid"] == pytest.approx(round(-40.0 + mid(far), 4))


def test_a_refused_roll_is_recorded_once_a_session_and_reason(tmp_path):
    from cherrypick.automations import db

    conn, tick = _paper_world(tmp_path, copy.deepcopy(EOD))
    tick(MON)
    tick("2026-11-30", minute=958, listed=[DEC, FAR])
    tick("2026-11-30", minute=959, listed=[DEC, FAR])
    rows_ = conn.execute("SELECT * FROM automations_decisions WHERE mode = 'roll'").fetchall()
    assert [(r["reason"], r["accepted"], r["detail"]) for r in rows_] == [("no_expiry", 0, f"roll:{MON}")]
    assert rows_[0]["occurrences"] == 2
    (pos,) = db.open_positions(conn)
    assert pos["position_id"] == f"roll:{MON}"


def test_the_boundary_is_journaled_once_across_entries(tmp_path):
    from cherrypick.automations import db

    conn, tick = _paper_world(tmp_path, copy.deepcopy(EOD))
    tick(MON)
    db.close_position(conn, f"roll:{MON}", {"status": "closed", "exit_reason": "stop"})
    tick("2026-11-30")
    assert db.position(conn, "roll:2026-11-30")["rolled_from"] is None  # a fresh entry, not a roll
    breaks = [b for b in db.measurement_breaks(conn) if b["key"] == "short_leg_roll:roll"]
    assert [b["break_date"] for b in breaks] == [MON]


def test_the_builder_schema_offers_the_roll_and_what_it_rolls_on():
    from cherrypick.automations import builderform

    s = builderform.schema()
    assert "roll" in s["exits"] and s["roll_on"] == arms.ROLL_ON
    assert s["words"]["exits"]["roll"]["label"] == "Roll the short"


def test_the_new_expiry_is_never_inside_a_close_at_dte_that_does_not_roll():
    only_time = rolling()
    only_time["expiry"] = {"kind": "between", "min": 1, "max": 90, "prefer": "first"}
    only_time["exit"]["close_at_dte"] = 30
    only_time["exit"]["roll"]["on"] = ["time"]
    a, pos = entered(only_time)
    # On DEC's own session JAN is 28 days out, inside close_at_dte 30, which would close it whole.
    step = engine.exit_step(pos, ("time", 900), market(DEC, minute=900))
    assert step[0] == "roll" and step[2].expiry == FEB
