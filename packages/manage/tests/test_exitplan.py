"""The exit plan shown at entry is the one the daily review judges the opened trade by (user, 2027-01-01)."""

import ast
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from test_evaluate import leg
from test_time_exit_entered_inside import chain

from cherrypick.manage import evaluate as ev
from cherrypick.manage import exitplan, timespreads
from cherrypick.manage import rules as _rules

RULES = _rules.effective(None)[0]
SESSION = date(2027, 1, 4)


def occ(symbol, exp, right, strike):
    return f"{symbol:<6}{exp.replace('-', '')[2:]}{right}{int(strike * 1000):08d}"


def quote(mid):
    return {"bid": round(mid - 0.05, 2), "ask": round(mid + 0.05, 2)}


def side(right, strike, exp, mid):
    return {"strike": strike, "option": occ("XYZ", exp, right, strike), **quote(mid)}


def lists(exp, earnings=None):
    """One row on every list, as technicals writes them."""
    base = {"symbol": "XYZ", "spot": 100.0, "expiry": exp, "earnings_date": earnings}
    put, call = side("P", 90.0, exp, 1.0), side("C", 110.0, exp, 1.0)

    def single(o):
        return {**base, **o, "mid": 1.0, "working": 0.98, "trade": {"fee_open": 1.14}}

    return {
        "session": SESSION.isoformat(),
        "built_at": "2027-01-04T20:10:00+00:00",
        "lists": {
            "short-puts": [single(put)],
            "covered-calls": [single(call)],
            "credit-spreads": [
                {
                    **base,
                    "spread": "put",
                    "short": side("P", 95.0, exp, 2.5),
                    "widths": [
                        {
                            "long": 90.0,
                            "long_option": occ("XYZ", exp, "P", 90.0),
                            "credit": 1.5,
                            "credit_mid": 1.5,
                            "trade": {"fee_open": 2.24},
                        },
                        {"unit": "strikes", "size": 5},
                    ],
                }
            ],
            "debit-spreads": [
                {
                    **base,
                    "spread": "call",
                    "long": side("C", 100.0, exp, 4.0),
                    "widths": [
                        {"short": side("C", 105.0, exp, 2.0), "debit": 2.0, "trade": {"fee_open": 2.24}}
                    ],
                }
            ],
            "jade-lizards": [
                {
                    **base,
                    "classic": {
                        "credit": 2.0,
                        "trade": {"fee_open": 3.37},
                        "legs": [
                            {**side("P", 90.0, exp, 1.5), "right": "P", "qty": -1},
                            {**side("C", 110.0, exp, 1.0), "right": "C", "qty": -1},
                            {**side("C", 111.0, exp, 0.5), "right": "C", "qty": 1},
                        ],
                    },
                    "defined": None,
                }
            ],
        },
    }


def plans(exp, rules=RULES, **kw):
    return {k.split("|")[0]: v for k, v in exitplan.for_lists(lists(exp, **kw), rules).items()}


def out(days):
    return (SESSION + timedelta(days=days)).isoformat()


# How long a pick has to run: each length takes its last day from a different rule.
LENGTHS = [(50, "time_exit"), (40, "days_held"), (30, "expiry")]


@pytest.mark.parametrize("days,rule", LENGTHS)
@pytest.mark.parametrize(
    "name,legs",
    [
        ("credit-spreads", lambda e: [leg(-1, "P", 95, e, 2.5, 2.1), leg(1, "P", 90, e, 1.0, 0.9)]),
        ("debit-spreads", lambda e: [leg(1, "C", 100, e, 4.0, 4.6), leg(-1, "C", 105, e, 2.0, 2.2)]),
    ],
)
def test_a_list_row_and_the_opened_trade_agree(name, legs, days, rule):
    exp = out(days)
    p = plans(exp)[name]
    held = legs(exp)
    # The same trade a day later, at other prices: the levels are the entry's.
    t = ev.evaluate_trade(
        "XYZ",
        held,
        {"last": 101.0},
        SESSION + timedelta(days=1),
        None,
        RULES,
        chain(SESSION.isoformat(), held),
    )
    levels = t["exit_levels"]
    assert p["kind"] == t["kind"] and p["shape"] == t["shape"]
    for part in ("take_profit", "stop"):
        assert p[part]["price"] == pytest.approx(abs(levels[part]["close_value"]) / 100)
    assert p["time_exit"]["date"] == levels["time_exit"]["date"]
    assert p["time_exit"]["rule"].endswith(rule)


def test_dollars_are_after_both_fees_and_use_the_lists_own_opening_fee():
    p = plans(out(50))["short-puts"]
    assert p["fee_open"] == 1.14
    assert p["take_profit"]["price"] == pytest.approx(0.49) and p["take_profit"]["side"] == "buy"
    assert p["take_profit"]["dollars"] == pytest.approx(98 - 49 - 1.14 - p["fee_close"])
    assert p["stop"]["dollars"] == pytest.approx(98 - 196 - 1.14 - p["fee_close"])
    d = plans(out(50))["debit-spreads"]
    assert d["take_profit"]["side"] == "sell" and d["stop"]["basis"] == "debit"
    assert d["stop"]["dollars"] == pytest.approx(-100 - 2.24 - d["fee_close"])


def test_a_covered_call_has_no_stop_and_still_has_a_last_day():
    for days, rule in LENGTHS[:2]:
        p = plans(out(days))["covered-calls"]
        assert p["shape"] == "covered call" and p["stop"] is None
        assert p["time_exit"]["rule"].endswith(rule)


def test_a_short_dated_covered_call_is_held_to_its_expiry():
    assert plans(out(30))["covered-calls"]["time_exit"] is None


def test_a_trade_opened_in_its_last_days_shows_no_day_already_past():
    legs = [leg(-1, "P", 95, "2027-01-08", 2.5, 2.5), leg(1, "P", 90, "2027-01-08", 1.0, 1.0)]
    day = date(2027, 1, 6)
    t = ev.evaluate_trade("XYZ", legs, {"last": 100.0}, day, None, RULES, chain(day.isoformat(), legs))
    assert "time_exit" not in t["exit_levels"]


def test_a_credit_over_half_the_width_stops_at_half_the_most_it_can_lose():
    exp = out(50)
    doc = lists(exp)
    w = doc["lists"]["credit-spreads"][0]["widths"][0]
    w["credit"] = w["credit_mid"] = 2.75
    p = next(v for k, v in exitplan.for_lists(doc, RULES).items() if k.startswith("credit"))
    assert p["stop"]["basis"] == "max_loss" and p["stop"]["price"] == pytest.approx(3.875)
    assert p["stop"]["share"] == 0.5


def test_each_line_says_what_share_of_what():
    made = plans(out(50))
    for name, gain, basis, loss in (
        ("credit-spreads", 0.5, "credit", 1),
        ("debit-spreads", 0.75, "debit", 0.5),
    ):
        p = made[name]
        assert (p["take_profit"]["share"], p["stop"]["basis"], p["stop"]["share"]) == (gain, basis, loss)
        assert p["risk_cap"] == RULES["portfolio"]["candidates"]["per_trade_risk_pct"]


def test_the_rules_pick_and_each_selection_have_a_plan_of_their_own():
    exp = out(50)
    doc = lists(exp)
    row = doc["lists"]["credit-spreads"][0]

    def width(strike, credit):
        return {
            "long": strike,
            "long_option": occ("XYZ", exp, "P", strike),
            "credit": credit,
            "credit_mid": credit,
        }

    row["pick"] = width(85.0, 2.0)
    row["selections"] = {"a": {"short": side("P", 92.0, exp, 1.8), **width(87.0, 0.9)}, "b": None}
    made = exitplan.for_lists(doc, RULES)
    for sold, bought in ((95.0, 90.0), (95.0, 85.0), (92.0, 87.0)):
        k = exitplan.key("credit-spreads", [occ("XYZ", exp, "P", sold), occ("XYZ", exp, "P", bought)])
        assert made[k]["shape"] == "credit spread"


def test_a_date_the_calendar_moved_says_which_day_it_counted_to():
    p = plans(out(40))["credit-spreads"]["time_exit"]  # 30 days on is Wednesday Feb 3
    assert (p["date"], p["falls_on"], p["count"]) == ("2027-02-03", None, 30)
    legs = [exitplan._leg(occ("XYZ", "2027-03-19", "P", 90), "P", 90, "2027-03-19", -1, 1.0)]
    moved = exitplan.plan("XYZ", legs, session=date(2027, 1, 14), price=1.0, spot=100.0, rules=RULES)
    assert moved["time_exit"]["rule"] == "days_held"
    assert (moved["time_exit"]["date"], moved["time_exit"]["falls_on"]) == ("2027-02-16", "2027-02-13")


def test_a_report_is_named_only_when_the_plan_still_holds_the_trade():
    assert plans(out(50), earnings="2027-01-20")["short-puts"]["earnings"] == "2027-01-20"
    assert plans(out(50), earnings="2027-02-20")["short-puts"]["earnings"] is None


def time_spread(kind, front, back, long_strike, short_strike, long_mid, short_mid):
    return {
        "underlying": "XYZ",
        "kind": kind,
        "spot": 100.0,
        "earnings_date": None,
        "front": front,
        "back": back,
        "long": {"strike": long_strike, "right": "C", "option": occ("XYZ", back, "C", long_strike)},
        "short": {"strike": short_strike, "right": "C", "option": occ("XYZ", front, "C", short_strike)},
        "debit_mid": round(long_mid - short_mid, 2),
        "entry_quotes": [[long_mid - 0.05, long_mid + 0.05], [short_mid - 0.05, short_mid + 0.05]],
    }


def test_a_calendar_comes_off_whole_before_its_short_expires_however_near_it_is():
    row = time_spread("call calendar", "2027-01-15", "2027-02-19", 100.0, 100.0, 5.0, 2.5)
    (r,) = exitplan.planned([row], SESSION, RULES)
    assert r["exit_plan"]["time_exit"]["date"] == r["roll_by"] == "2027-01-12"
    assert r["exit_plan"]["time_exit"]["rule"] == "expiry"
    assert r["take_profit"] == pytest.approx(3.12, abs=0.01) and r["value_stop"] == 1.25


def test_a_diagonals_target_is_capped_as_the_review_caps_it():
    row = time_spread("call diagonal", "2027-01-15", "2027-02-19", 90.0, 105.0, 12.0, 1.0)
    (r,) = exitplan.planned([row], SESSION, RULES)
    assert r["exit_plan"]["take_profit"]["capped"] is True
    assert r["exit_plan"]["take_profit"]["share"] == RULES["debit"]["take_profit"]["max_gain_cap"]["share"]
    assert r["take_profit"] < round(11.0 * 1.75, 2)


def test_the_portfolio_page_shows_the_plans_target_too(monkeypatch):
    row = time_spread("call diagonal", "2027-01-15", "2027-02-19", 90.0, 105.0, 12.0, 1.0)
    row.update(direction="neutral", max_loss=1100.0, net_delta=1.0, beta=1.0, sector=None, take_profit=19.25)
    monkeypatch.setattr(timespreads, "build_all", lambda *a: {"rows": [row], "dropped": {}})
    book = {"net_liq": 1e6, "buying_power_used": 0.0, "bwd": 0.0, "stress": []}
    got = timespreads.suggest({"rows": [{"symbol": "XYZ"}]}, book, [], SESSION, RULES, None, 500.0)
    (r,) = got["fits"] + got["too_big"]
    assert r["take_profit"] == round(r["exit_plan"]["take_profit"]["price"], 2) < 19.25


def test_no_plan_is_made_for_a_leg_without_a_quote():
    doc = lists(out(50))
    doc["lists"]["debit-spreads"][0]["long"]["bid"] = None
    assert plans(out(50))["debit-spreads"] is not None
    made = exitplan.for_lists(doc, RULES)
    assert next(v for k, v in made.items() if k.startswith("debit")) is None


def test_the_command_writes_one_file_and_names_the_build_it_came_from(tmp_path):
    src = tmp_path / "lists.json"
    src.write_text(json.dumps(lists(out(50))), encoding="utf-8")
    home = tmp_path / "manage"
    env = {**os.environ, "MANAGE_DATA_DIR": str(home), "CHERRYPICK_HOME": str(tmp_path / "home")}
    r = subprocess.run(
        [sys.executable, "-m", "cherrypick.manage", "exit-plans", "--lists", str(src)],
        capture_output=True,
        text=True,
        env=env,
    )
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["plans"] == 5
    assert [p.name for p in home.iterdir()] == ["exit-plans-2027-01-04.json"]
    doc = json.loads((home / "exit-plans-2027-01-04.json").read_text(encoding="utf-8"))
    assert doc["lists_built_at"] == "2027-01-04T20:10:00+00:00"
    exp = out(50)
    assert exitplan.key("short-puts", [occ("XYZ", exp, "P", 90.0)]) in doc["plans"]


def test_the_plan_reaches_no_broker_network_or_order():
    text = Path(exitplan.__file__).read_text(encoding="utf-8")
    nodes = [n for n in ast.walk(ast.parse(text)) if isinstance(n, (ast.Import, ast.ImportFrom))]
    found = {getattr(n, "module", None) or n.names[0].name for n in nodes}
    assert found == {"__future__", "datetime", "typing", "cherrypick.core", "cherrypick.manage"}
