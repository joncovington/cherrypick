"""The stress limit by trade, one name's normal day, the hold on new ideas and the reports ahead.

Synthetic books throughout: 500 is the benchmark, net liq 10,000."""

import copy
import math

import pytest

from cherrypick.manage import candidates, exitplan, limits, portfolio, pricing, timespreads
from cherrypick.manage import rules as _rules

RULES = _rules.DEFAULT_RULES
IRA = {"margin_or_cash": "Cash", "type_name": "Roth IRA"}
MARGIN = {"margin_or_cash": "Margin", "type_name": "Individual"}


def leg(qty, right=None, strike=None, dte=30, iv=0.40, expiration="2027-01-15", priced=True, **over):
    out = {
        "symbol": f"{right or 'SH'}{strike}-{expiration}",
        "label": f"{qty:+g} {strike}{right or ' shares'}",
        "quantity": qty,
        "right": right,
        "strike": strike,
        "dte": dte if right else None,
        "years": dte / 365.0 if right else 0.0,
        "iv": iv if right else None,
        "mid": 1.0,
        "expiration": expiration if right else None,
        "priced": priced,
    }
    return {**out, **over}


def trade(tid, underlying, spot, legs, **over):
    exp = min((x["expiration"] for x in legs if x["expiration"]), default=None)
    return {
        "trade_id": tid,
        "underlying": underlying,
        "spot": spot,
        "legs": legs,
        "nearest_expiry": exp,
        "nearest_short_expiry": exp,
        **over,
    }


def metrics(**names):
    out = {"SPY": {"last": 500.0, "beta": 1.0, "iv_index": 0.20}}
    for sym, (beta, iv) in names.items():
        out[sym] = {"beta": beta, "iv_index": iv}
    return out


def read(trades, m, kind=IRA, rules=RULES, greeks=None):
    return portfolio.reading(
        trades,
        m,
        "SPY",
        {"net_liquidating_value": 10_000.0, "used_derivative_buying_power": 0.0},
        kind,
        rules,
        greeks,
    )


def fired(r):
    return {g["rule"] for g in r["guidance"]}


def broker(spot, x, rate=0.04):
    g = pricing.greeks(spot, x["strike"], x["years"], 0.40, x["right"], rate)
    return {"delta": g["delta"], "iv": 0.40}


TWO = [
    trade("AAA-1", "AAA", 50.0, [leg(-1, "P", 45.0), leg(1, "P", 40.0)]),
    trade("AAA-2", "AAA", 50.0, [leg(-1, "P", 48.0, dte=60, expiration="2027-02-19")]),
    trade("BBB-1", "BBB", 100.0, [leg(10)]),
]
M = metrics(AAA=(1.5, 0.40), BBB=(1.0, 0.30))


# --------------------------------------------------------------------------- the stress, by trade
def test_the_trades_add_up_to_the_stress_and_to_the_books_own_repricing():
    s = read(TWO, M)["bands"]["stress"]
    assert [t["trade_id"] for t in s["trades"]] == ["AAA-2", "AAA-1", "BBB-1"]  # the worst first
    assert round(sum(t["pnl"] for t in s["trades"]), 2) == s["pnl"]
    assert s["trades"][2]["pnl"] == pytest.approx(-200.0)  # ten shares of a $100 beta-1 name, down 20%
    assert s["modeled"] == s["pnl"] and s["estimated"] == 0.0
    # The same repricing the vol expansion and the matrix go through.
    rows = [
        {
            "underlying": t["underlying"],
            "spot": t["spot"],
            "beta": M[t["underlying"]]["beta"],
            "legs": t["legs"],
        }
        for t in TWO
    ]
    total, _ = portfolio.book_pnl(rows, 500.0, 0.04, -0.20, 0.10, 0.0, True)
    assert s["pnl"] == pytest.approx(total, abs=0.02)


def test_a_trade_with_no_spot_is_estimated_from_the_brokers_greeks_and_marked():
    legs = [leg(-1, "P", 48.0)]
    known = read([trade("AAA-1", "AAA", 50.0, legs)], M)["bands"]["stress"]
    blind_legs = [leg(-1, "P", 48.0, iv=None)]  # no spot, so no IV was solved either
    r = read(
        [trade("AAA-1", "AAA", None, blind_legs)],
        M,
        greeks={blind_legs[0]["symbol"]: broker(50.0, blind_legs[0])},
    )
    s = r["bands"]["stress"]
    (t,) = s["trades"]
    assert t["estimated"] is True and t["not_priced"] == []
    assert s["pnl"] == pytest.approx(known["pnl"], rel=1e-3)  # the spot comes back out of the greeks
    assert s["modeled"] == 0.0 and s["estimated"] == s["pnl"] == t["pnl"]
    # Only the stress is estimated: the greeks still name the leg as unread.
    assert r["unmodelled_legs"] == ["-1 48.0P"] and r["bwd"] == 0.0


def test_a_trade_nothing_can_price_is_named_with_no_figure():
    blind = leg(-1, "P", 48.0, iv=None)
    s = read([trade("AAA-1", "AAA", None, [blind]), TWO[2]], M)["bands"]["stress"]
    row = next(t for t in s["trades"] if t["trade_id"] == "AAA-1")
    assert row["pnl"] is None and row["not_priced"] == ["-1 48.0P"]
    assert s["not_priced"] == ["AAA-1"] and s["pnl"] == pytest.approx(-200.0)


def test_a_name_with_no_beta_is_not_priced_never_zero():
    s = read([trade("CCC-1", "CCC", 50.0, [leg(10)])], M)["bands"]["stress"]
    assert s["trades"][0]["pnl"] is None and s["not_priced"] == ["CCC-1"] and s["left_out"] == ["CCC"]
    # Nothing was read, so the book has no figure either: not a zero that sits inside the limit.
    assert s["pnl"] is None and s["value"] is None and s["inside"] is None
    assert all(a["inside"] is not False for a in s["after"])


def test_half_a_spread_is_counted_as_a_loss_and_never_as_a_hedge():
    short, long_ = leg(-1, "P", 48.0), leg(1, "P", 45.0)
    blind = {"iv": None}
    hedge = read([trade("AAA-1", "AAA", 50.0, [{**short, **blind}, long_]), TWO[2]], M)["bands"]["stress"]
    row = next(t for t in hedge["trades"] if t["trade_id"] == "AAA-1")
    assert row["pnl"] is None and row["not_priced"] and hedge["pnl"] == pytest.approx(-200.0)
    naked = read([trade("AAA-1", "AAA", 50.0, [short, {**long_, **blind}]), TWO[2]], M)["bands"]["stress"]
    row = next(t for t in naked["trades"] if t["trade_id"] == "AAA-1")
    assert row["pnl"] < 0 and naked["not_priced"] == ["AAA-1"] and naked["pnl"] < -200.0


def test_what_the_stress_is_once_each_of_the_next_two_expiries_has_gone():
    s = read(TWO, M)["bands"]["stress"]
    by = {t["trade_id"]: t["pnl"] for t in s["trades"]}
    assert [a["expiration"] for a in s["after"]] == ["2027-01-15", "2027-02-19"]
    assert s["after"][0]["pnl"] == pytest.approx(by["AAA-2"] + by["BBB-1"], abs=0.02)
    assert s["after"][1]["pnl"] == pytest.approx(by["BBB-1"], abs=0.02)
    assert s["after"][1]["value"] == pytest.approx(-0.02)
    assert [a["trades"] for a in s["after"]] == [2, 1]
    assert [a["inside"] for a in s["after"]] == [a["value"] >= -0.20 for a in s["after"]]


def test_a_diagonal_goes_whole_so_its_long_never_reads_as_a_hedge_nobody_means_to_keep():
    diagonal = trade(
        "AAA-3", "AAA", 50.0, [leg(-1, "P", 48.0), leg(1, "P", 48.0, dte=200, expiration="2027-07-16")]
    )
    diagonal["nearest_short_expiry"] = "2027-01-15"
    s = read([diagonal, TWO[2]], M)["bands"]["stress"]
    assert s["after"][0]["pnl"] == pytest.approx(-200.0)


def test_a_margin_account_has_no_stress_band():
    assert read(TWO, M, kind=MARGIN)["bands"]["stress"] is None


# --------------------------------------------------------------------------- one name, one normal day
def test_a_names_normal_day_is_its_delta_times_its_own_implied_move():
    r = read([TWO[2]], M)
    n = r["underlyings"][0]["normal_day"]
    move = 0.30 * math.sqrt(1 / 365)
    assert n["move_pct"] == pytest.approx(move, abs=1e-5) and n["side"] == "down"
    assert n["dollars"] == pytest.approx(10 * 100.0 * move, abs=0.01)
    assert n["pct_net_liq"] == pytest.approx(n["dollars"] / 10_000.0, abs=1e-5)
    b = r["bands"]["name_day"]
    assert b["high"] == 0.005 and b["underlying"] == "BBB" and b["inside"] is True
    assert b["over"] == []


def test_a_name_over_its_normal_day_line_warns_and_can_be_excused():
    big = [trade("BBB-1", "BBB", 100.0, [leg(40)])]  # $63 on $10,000
    r = read(big, M)
    (g,) = [g for g in r["guidance"] if g["rule"] == "portfolio.name_day"]
    assert g["action"] == "REVIEW" and g["drivers"][0]["underlying"] == "BBB" and "0.6%" in g["reason"]
    assert r["bands"]["name_day"]["inside"] is False
    assert r["bands"]["name_day"]["over"] == ["BBB"]
    assert "portfolio.name_day" not in fired(read([TWO[2]], M))
    rules = copy.deepcopy(RULES)
    rules["positions"] = {"BBB": {"disable": ["portfolio.name_day"]}}
    assert "portfolio.name_day" not in fired(read(big, M, rules=rules))


def test_a_name_with_no_price_has_no_normal_day_rather_than_none_of_a_move():
    r = read([trade("AAA-1", "AAA", None, [leg(-1, "P", 48.0, iv=None)])], M)
    assert r["underlyings"][0]["normal_day"] is None
    assert r["bands"]["name_day"]["value"] is None and r["bands"]["name_day"]["left_out"] == ["AAA"]


# --------------------------------------------------------------------------- the hold on new ideas
def _entry():
    options, years = [], 45 / 365.0
    for k in range(35, 66):
        for right in ("C", "P"):
            if (right == "P" and k > 50) or (right == "C" and k < 50):
                continue
            mid = pricing.price(50.0, float(k), years, 0.30, right, 0.04)
            if mid >= 0.03:
                options.append(
                    {
                        "strike": float(k),
                        "right": right,
                        "option": f"X{right}{k}",
                        "bid": round(mid - 0.02, 4),
                        "ask": round(mid + 0.02, 4),
                        "volume": 50,
                        "open_interest": 500,
                        "passes": True,
                    }
                )
    return {
        "spot": 50.0,
        "expiry": "2026-12-03",
        "dte": 45,
        "beta": 1.0,
        "earnings_date": None,
        "stress": {"p01": -0.20},
        "options": options,
    }


def _book(stress):
    return {
        "net_liq": 100_000.0,
        "buying_power_used": 0.0,
        "theta": 0.0,
        "bwd": 0.0,
        "underlyings": [],
        "bands": {
            "delta": {"low": -1000.0, "high": 1000.0},
            "theta": {"high": 0.003},
            "buying_power": {"high": 0.50},
            "stress": stress,
        },
    }


def _band(value):
    pnl = value * 100_000.0
    return {
        "low": -0.20,
        "value": value,
        "pnl": pnl,
        "move": -0.20,
        "iv_shift": 0.10,
        "inside": value >= -0.20,
    }


def _suggest(stress, trades=(), entry=None):
    from datetime import date

    return candidates.suggest(
        {"symbols": {"AAA": entry or _entry()}},
        _book(stress),
        list(trades),
        date(2026, 10, 19),
        RULES,
        IRA,
        500.0,
    )


def test_over_the_stress_limit_every_new_idea_waits_and_says_what_it_would_make_the_stress():
    inside, over = _suggest(_band(-0.10)), _suggest(_band(-0.25))
    assert inside["fits"] and not inside["stress_hold"]
    assert over["fits"] == [] and over["stress_hold"] is True and over["waiting"]
    for r in over["waiting"]:
        assert r["binding"] == "stress limit" and r["units"] == 0 and r["if_room"]["units"] >= 1
    put = next(r for r in inside["fits"] if r["kind"] == "short_put")
    (o,) = put["legs"]
    q = o["quantity"] * put["units"]
    row = {"spot": 50.0, "legs": [{**leg(q, "P", o["strike"], dte=45), "iv": o["iv"]}]}
    adds = portfolio.name_pnl(row, 40.0, 0.04, 0.10, 0.0, True)
    assert put["stress_after_pct"] == pytest.approx(-0.10 + adds / 100_000.0, abs=2e-4)


def test_the_hold_survives_the_list_sized_without_the_earnings_trades():
    held = {
        "trade_id": "E",
        "underlying": "E",
        "legs": [],
        "earnings_trade": {"report": "2026-10-20", "passed": False},
        "profile": {"max_loss_from_open": -500.0, "unbounded_low": False, "unbounded_high": False},
    }
    assert _suggest(_band(-0.10), [held])["ex_earnings"]["fits"]
    assert _suggest(_band(-0.25), [held])["ex_earnings"]["fits"] == []


def test_no_stress_band_holds_nothing_and_an_idea_without_beta_states_no_stress():
    out = _suggest(None)
    assert out["fits"] and not out["stress_hold"]
    assert all(r["stress_after_pct"] is None for r in out["fits"])
    assert all(
        r["stress_after_pct"] is None
        for r in _suggest(_band(-0.10), entry={**_entry(), "beta": None})["fits"]
    )


def test_a_time_spread_is_a_new_idea_too(monkeypatch):
    row = {
        "underlying": "AAA",
        "kind": "call calendar",
        "direction": "neutral",
        "max_loss": 100.0,
        "net_delta": 1.0,
        "beta": 1.0,
        "spot": 50.0,
        "sector": None,
    }
    monkeypatch.setattr(timespreads, "build_all", lambda *a: {"rows": [row], "dropped": {}})
    monkeypatch.setattr(exitplan, "planned", lambda rows, *a: rows)
    from datetime import date

    def run(stress):
        doc = {"rows": [{"symbol": "AAA"}]}
        return timespreads.suggest(doc, _book(stress), [], date(2026, 10, 19), RULES, IRA, 500.0)

    assert run(_band(-0.10))["fits_total"] == 1
    held = run(_band(-0.25))
    assert held["fits"] == [] and held["too_big"][0]["binding"] == "stress limit"


# --------------------------------------------------------------------------- reports, and the limits table
def test_each_report_before_an_expiry_is_listed_with_the_most_its_trade_can_lose():
    er = {"date": "2027-01-10", "time_of_day": "BTO", "before_nearest_short_expiry": True}
    t = {**TWO[0], "earnings": er, "profile": {"downside_from_now": -420.0, "max_loss_from_open": -380.0}}
    assert read([t, TWO[2]], M)["ladder"]["earnings"]["reports"] == [
        {
            "trade_id": "AAA-1",
            "underlying": "AAA",
            "date": "2027-01-10",
            "time_of_day": "BTO",
            "expiration": "2027-01-15",
            "downside": -420.0,
        }
    ]


def test_the_limits_table_carries_the_stress_and_the_largest_name():
    r = read([trade("BBB-1", "BBB", 100.0, [leg(160)])], M)
    rows = {x["id"]: x for x in limits.reading(r, [], [], IRA, RULES)["rows"]}
    assert rows["stress"]["state"] == "over" and rows["stress"]["low"] == -0.2
    assert rows["name_day"]["state"] == "over" and "BBB" in rows["name_day"]["label"]
    ids = [x["id"] for x in limits.reading(read(TWO, M, kind=MARGIN), [], [], MARGIN, RULES)["rows"]]
    assert "stress" not in ids and "name_day" in ids
