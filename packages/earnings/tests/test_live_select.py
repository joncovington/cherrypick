"""Which paper condors the live path would trade, and why it refuses the rest."""

import json
from datetime import datetime

import pytest
from cherrypick.core.clock import ET

from cherrypick.earnings import live_select as ls

SESSION = "2027-01-14"
AT = datetime(2027, 1, 14, 15, 37, tzinfo=ET).timestamp()
KEEP = {"dispersion": 0.05, "iv_rv_ratio": 1.5, "implied_vs_avg_actual": 1.0, "composite_score": 1.0}
LIMITS = ls.Limits(max_trade_dollars=1500, max_total_dollars=5000, max_positions=3, floor_share=0.9)


def row(symbol="AAA", *, score=1.0, credit=3.0, width=10, **kw):
    strikes = (("C", 110, "Sell"), ("P", 90, "Sell"), ("C", 110 + width, "Buy"), ("P", 90 - width, "Buy"))
    legs = [
        {
            "symbol": f"{symbol:<6}270115{right}{strike * 1000:08d}",
            "action": f"{side} to Open",
            "quantity": 1,
        }
        for right, strike, side in strikes
    ]
    base = {
        "order_id": f"filtered-{symbol}",
        "arm": "filtered:iron_condor",
        "strategy": "iron_condor",
        "status": "open",
        "symbol": symbol,
        "opened_at": AT,
        "entry_credit": credit,
        "legs_json": json.dumps(legs),
        "entry_context": json.dumps({**KEEP, "composite_score": score}),
    }
    return {**base, **kw}


def review(symbol="AAA", assumed=0, date=SESSION):
    return {"symbol": symbol, "scan_date": date, "timing_assumed": assumed}


def pick(rows, *, reviews=None, limits=LIMITS, held=(), block_list=None):
    reviews = [review(r["symbol"]) for r in rows] if reviews is None else reviews
    out = ls.select(rows, reviews, SESSION, limits=limits, held=held, block_list=block_list)
    return [c["symbol"] for c in out["selected"]], {r["symbol"]: r["reason"] for r in out["refused"]}


def test_only_the_filtered_condors_opened_this_session_are_candidates():
    others = [
        row("BBB", arm="strat_test:iron_condor"),
        row("CCC", arm="filtered:iron_fly", strategy="iron_fly"),
        row("DDD", arm="exit:protect-breakeven:iron_condor"),
        row("EEE", status="closed"),
        row("FFF", opened_at=AT - 86400),
        row("GGG", opened_at=None),
    ]
    assert pick([row(), *others]) == (["AAA"], {})


@pytest.mark.parametrize(
    ("missing", "rule"),
    [("dispersion", "dispersion_ge_0.10"), ("iv_rv_ratio", "cheap_options")],
)
def test_a_missing_covariate_is_refused(missing, rule):
    context = json.dumps({**KEEP, missing: None})
    assert pick([row(entry_context=context)]) == ([], {"AAA": f"covariate_missing:{rule}"})


def test_a_row_the_rule_skips_is_refused():
    context = json.dumps({**KEEP, "dispersion": 0.2})
    assert pick([row(entry_context=context)]) == ([], {"AAA": "rule_skips:dispersion_ge_0.10"})


@pytest.mark.parametrize(
    ("reviews", "reason"),
    [
        ([review(assumed=1)], "timing_assumed"),
        ([review(assumed=0), review(assumed=1)], "timing_assumed"),
        ([review(assumed=None)], "timing_unknown"),
        ([], "timing_unknown"),
        ([review(date="2027-01-13")], "timing_unknown"),
    ],
)
def test_a_report_time_not_stated_is_refused(reviews, reason):
    assert pick([row()], reviews=reviews) == ([], {"AAA": reason})


def test_the_best_scores_go_first_and_ties_go_by_symbol():
    rows = [row("CCC", score=1.0), row("BBB", score=1.0), row("AAA", score=0.5), row("DDD", score=2.0)]
    selected, refused = pick(rows)
    assert selected == ["DDD", "BBB", "CCC"] and refused == {"AAA": "position_cap"}


@pytest.mark.parametrize("score", [None, "high", float("nan")])
def test_a_row_without_a_score_is_refused(score):
    assert pick([row(score=score)]) == ([], {"AAA": "no_score"})


@pytest.mark.parametrize(
    ("kw", "reason"),
    [
        ({"rows": [row(width=20)]}, "trade_cap"),
        ({"rows": [row()], "held": [ls.Exposure("ZZZ", 4500)]}, "total_cap"),
        ({"rows": [row()], "held": [ls.Exposure(s, 1) for s in ("X", "Y", "Z")]}, "position_cap"),
        ({"rows": [row()], "held": [ls.Exposure("AAA", 1)]}, "symbol_held"),
        (
            {"rows": [row()], "held": [ls.Exposure("BBB", 1)], "block_list": [["X"], ["AAA", "BBB"]]},
            "correlation_block",
        ),
    ],
)
def test_each_cap_refuses_with_its_own_reason(kw, reason):
    assert pick(kw.pop("rows"), **kw) == ([], {"AAA": reason})


def test_a_refused_name_gives_its_place_to_the_next():
    rows = [row("AAA", score=3), row("BBB", score=2), row("CCC", score=1)]
    limits = ls.Limits(1500, 5000, 2, 0.9)
    assert pick(rows, limits=limits, block_list=[["AAA", "BBB"]]) == (
        ["AAA", "CCC"],
        {"BBB": "correlation_block"},
    )


def test_the_total_counts_what_was_selected_before():
    rows = [row("AAA", score=2), row("BBB", score=1)]
    assert pick(rows, limits=ls.Limits(1500, 1400, 3, 0.9)) == (["AAA"], {"BBB": "total_cap"})


def test_the_worst_case_is_taken_at_the_floor_not_at_the_twins_credit():
    """$10 wide at 3.00 loses $700; at the 2.70 floor it loses $730, which is what the cap must see."""
    assert pick([row()], limits=ls.Limits(730, 5000, 3, 0.9)) == (["AAA"], {})
    assert pick([row()], limits=ls.Limits(729, 5000, 3, 0.9)) == ([], {"AAA": "trade_cap"})


def test_a_malformed_row_is_refused_and_does_not_stop_the_others():
    selected, refused = pick([row(legs_json="[]"), row("BBB", entry_credit=None), row("CCC")])
    assert selected == ["CCC"]
    assert all(reason.startswith("malformed") for reason in refused.values()) and len(refused) == 2


@pytest.mark.parametrize(
    "bad",
    [
        (None, 1, 1, 0.9),
        (0, 1, 1, 0.9),
        (1, None, 1, 0.9),
        (1, 1, 0, 0.9),
        (1, 1, 1.5, 0.9),
        (1, 1, None, 0.9),
        (1, 1, 1, None),
        (1, 1, 1, 1.1),
        (float("nan"), 1, 1, 0.9),
        (True, 1, 1, 0.9),
    ],
)
def test_a_limit_that_does_not_read_raises(bad):
    try:
        ls.Limits(*bad)
        read = True
    except ValueError:
        read = False
    assert not read
