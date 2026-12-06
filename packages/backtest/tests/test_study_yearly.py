"""The yearly rule (#1771): one run cut at every year over the history up to the declaration, judged
on the overall bars and on beating bills year by year, with the sessions after the declaration left
unread for the forward check. Invented trades."""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import reported as kit_reported
from cherrypick.backtest.study import rule as ru
from cherrypick.backtest.study import run as study_run

DECLARED = "2026-03-02"
RULE = {
    "t_bar": 2.0,
    "min_n": 80,
    "tail": {"per_year": "sample", "resamples": 1000, "seed": 7},
    "delta": False,
    "splits": "yearly",
    "years": {
        "declared": DECLARED,
        "min_trades": 20,
        "baseline": "control",
        "forward": {"sessions": 40, "min_trades": 10, "kill_z": -2.0, "drift_z": -1.0},
    },
}
FORWARD = RULE["years"]["forward"]


def year(y, mean, n=50, sd=0.0005, seed=1, rate=0.0):
    """`n` weekly trades in year `y`, each net drawn around `mean`."""
    rng = random.Random(seed * 10_000 + y)
    d0 = date(y, 1, 5)
    return [
        {
            "date": (d0 + timedelta(days=7 * i)).isoformat(),
            "net": rng.gauss(mean, sd),
            "bp": 1.0,
            "days": 7,
            "rate": rate,
        }
        for i in range(n)
    ]


def history(means, first=2020, **kw):
    return [r for i, m in enumerate(means) for r in year(first + i, m, **kw)]


UP, DOWN = 0.004, -0.0005
CONTROL = history([UP] * 6)


def judge(arms, rule=RULE):
    return ru.evaluate(rule, {"control": CONTROL, **arms})


# --- the rule ---------------------------------------------------------------------------------------


def test_a_yearly_rule_is_accepted_and_needs_no_holdout_floor():
    assert ru.check_rule(RULE) is RULE


@pytest.mark.parametrize("zs", [{"kill_z": -2, "drift_z": -1}, {"drift_z": 0}, {"drift_z": 0.0}])
def test_whole_z_values_and_a_drift_z_of_zero_are_accepted(zs):
    rule = {**RULE, "years": {**RULE["years"], "forward": {**FORWARD, **zs}}}
    assert ru.check_rule(rule) is rule


@pytest.mark.parametrize(
    "change, said",
    [
        ({"years": None}, "years"),
        ({"holdout_min_n": 30}, "holdout"),
        ({"splits": []}, "years"),
        ({"splits": "monthly", "years": None, "holdout_min_n": 30}, "splits is a list"),
        ({"years": {**RULE["years"], "declared": "2026-02-30"}}, "declared"),
        ({"years": {**RULE["years"], "declared": "20260302"}}, "declared"),
        ({"years": {**RULE["years"], "min_trades": 0}}, "min_trades"),
        ({"years": {**RULE["years"], "baseline": ""}}, "baseline"),
        ({"years": {**RULE["years"], "forward": {"sessions": 40, "min_trades": 10}}}, "forward"),
        ({"years": {**RULE["years"], "forward": {**FORWARD, "sessions": 0}}}, "sessions and min_trades"),
        ({"years": {**RULE["years"], "forward": {**FORWARD, "min_trades": 2.5}}}, "sessions and min_trades"),
        ({"years": {**RULE["years"], "forward": {**FORWARD, "kill_z": -1.0}}}, "kill_z < drift_z"),
        ({"years": {**RULE["years"], "forward": {**FORWARD, "drift_z": 0.5}}}, "kill_z < drift_z"),
        ({"years": {**RULE["years"], "forward": {**FORWARD, "drift_z": False}}}, "kill_z < drift_z"),
        ({"years": {**RULE["years"], "forward": {**FORWARD, "drift_z": "-1"}}}, "kill_z < drift_z"),
        ({"years": {**RULE["years"], "forward": {**FORWARD, "z": 1}}}, "forward"),
        ({"years": {**RULE["years"], "forward": {**FORWARD, "kill_z": float("-inf")}}}, "kill_z < drift_z"),
        ({"years": {**RULE["years"], "extra": 1}}, "years"),
    ],
)
def test_a_yearly_rule_of_any_other_shape_is_refused(change, said):
    rule = {**RULE, **change}
    if rule.get("years") is None:
        rule.pop("years")
    with pytest.raises(ru.BadRule, match=said):
        ru.check_rule(rule)


def test_year_cuts_run_from_the_first_trade_to_the_declaration():
    assert ru.year_cuts("2020-03-02", "2023-06-15") == [
        "2021-01-01",
        "2022-01-01",
        "2023-01-01",
        "2023-06-15",
    ]
    assert ru.year_cuts("2020-03-02", "2022-01-01") == ["2021-01-01", "2022-01-01"]
    assert ru.year_cuts("2023-07-01", "2023-06-15") == ["2023-06-15"]


def test_a_part_is_found_only_among_dates():
    with pytest.raises(TypeError):
        ru.part_of("2021-01-01", "yearly")


# --- the parts ---------------------------------------------------------------------------------------


def test_each_year_is_a_part_and_the_sessions_after_the_declaration_are_not_read():
    forward = [{**r, "net": -1.0} for r in year(2026, UP)[9:]]  # dated from the declaration on
    block = judge({"A": history([UP] * 6) + forward})
    a = block["arms"]["A"]
    assert block["splits"] == ru.year_cuts("2020-01-05", DECLARED)
    assert [(p["from"], p["before"]) for p in a["parts"]][:2] == [
        (None, "2021-01-01"),
        ("2021-01-01", "2022-01-01"),
    ]
    assert a["parts"][-1] == {"from": DECLARED, "before": None, "n": len(forward), "verdict": ru.NOT_READ}
    assert a["verdict"] == ck.PASS and a["n"] == 300
    assert a["history"]["n"] == 300 and (a["history"]["from"], a["history"]["before"]) == (None, DECLARED)


def test_a_rule_with_listed_splits_judges_as_before_and_writes_no_cuts():
    rule = {k: v for k, v in RULE.items() if k != "years"} | {"splits": ["2023-01-01"], "holdout_min_n": 30}
    block = ru.evaluate(rule, {"A": history([UP] * 6)})
    assert "splits" not in block and "history" not in block["arms"]["A"]
    assert ru.cuts_of(block) == ["2023-01-01"]


def test_what_is_reported_beside_a_yearly_verdict_leaves_the_forward_sessions_out():
    rows = history([UP] * 7)
    block = judge({"A": rows})
    kept = kit_reported.only_read(rows, kit_reported.read_parts(block)["A"], ru.cuts_of(block))
    assert kept and all(r["date"] < DECLARED for r in kept) and len(kept) < len(rows)


# --- the year bar -----------------------------------------------------------------------------------


def years_of(block, arm="A"):
    return block["arms"][arm]["years"]


def test_beating_bills_in_a_majority_of_counted_years_passes():
    block = judge({"A": history([UP, UP, DOWN, UP, UP, DOWN])})
    assert years_of(block) | {"verdict": None} == {
        "counted": 6, "above_zero": 4, "beat_bills": 4, "hard": 0, "hard_beat": 0,
        "majority": True, "hard_half": None, "verdict": None,
    }  # fmt: skip
    assert block["verdict"]["A"] == ck.PASS


def test_half_the_counted_years_is_not_a_majority():
    block = judge({"A": history([UP, DOWN, UP, DOWN, UP, DOWN], sd=0.0001)})
    assert years_of(block)["majority"] is False
    a = block["arms"]["A"]
    assert a["history"]["verdict"] == ck.PASS and a["verdict"] == ck.FAIL and a["failed"] == ["years"]


def test_a_year_under_the_floor_is_shown_and_not_counted():
    rows = history([UP, UP, UP]) + year(2023, DOWN, n=10) + history([DOWN, DOWN], first=2024)
    block = judge({"A": rows + year(2026, UP, n=8)})
    y2023 = block["arms"]["A"]["parts"][3]
    assert y2023["n"] == 10 and y2023["counted"] is False and y2023["verdict"] == ck.NO_VERDICT
    assert years_of(block)["counted"] == 5 and years_of(block)["beat_bills"] == 3
    assert years_of(block)["above_zero"] == 3  # the 2026 year above zero is under the floor


def test_a_year_above_zero_can_still_fall_short_of_bills():
    rate = 0.30  # a week's bill on 1 at 30% a year is about 0.0058, above UP
    block = judge({"A": history([UP] * 6, rate=rate)})
    first = block["arms"]["A"]["parts"][0]
    assert first["net"] > 0 and first["above_zero"] is True
    assert first["excess"] < 0 and first["beat_bills"] is False and first["verdict"] == ck.FAIL
    assert years_of(block)["above_zero"] == 6 and years_of(block)["beat_bills"] == 0


# --- hard years -------------------------------------------------------------------------------------

LOSING_CONTROL = history([UP, DOWN, UP, DOWN, UP, UP])


def test_the_baselines_losing_years_are_hard_and_half_of_them_is_enough():
    arm = history([UP, UP, UP, DOWN, UP, UP])
    block = ru.evaluate(RULE, {"control": LOSING_CONTROL, "A": arm})
    parts = block["arms"]["A"]["parts"]
    assert [p["hard"] for p in parts[:6]] == [False, True, False, True, False, False]
    assert years_of(block)["hard"] == 2 and years_of(block)["hard_beat"] == 1
    assert years_of(block)["hard_half"] is True and block["verdict"]["A"] == ck.PASS


def test_an_arm_that_beats_bills_in_no_hard_year_fails_whatever_its_majority():
    arm = history([UP, DOWN, UP, DOWN, UP, UP])
    block = ru.evaluate(RULE, {"control": LOSING_CONTROL, "A": arm})
    assert years_of(block)["majority"] is True and years_of(block)["hard_half"] is False
    assert block["verdict"]["A"] == ck.FAIL and block["arms"]["A"]["failed"] == ["years"]


def test_the_baseline_is_not_judged_on_the_hard_years_it_names():
    block = ru.evaluate(RULE, {"control": LOSING_CONTROL, "A": history([UP] * 6)})
    assert years_of(block, "control")["hard"] == 2 and years_of(block, "control")["hard_half"] is None
    assert block["verdict"]["control"] == ck.PASS


def test_a_baseline_year_under_the_floor_is_not_hard():
    control = history([UP]) + year(2021, DOWN, n=10) + history([UP] * 4, first=2022)
    block = ru.evaluate(RULE, {"control": control, "A": history([UP] * 6)})
    assert years_of(block)["hard"] == 0


def test_an_arms_hard_year_under_its_floor_is_not_counted_among_its_hard_years():
    arm = history([UP]) + year(2021, UP, n=10) + history([UP] * 4, first=2022)
    block = ru.evaluate(RULE, {"control": LOSING_CONTROL, "A": arm})
    assert block["arms"]["A"]["parts"][1]["hard"] is True
    assert years_of(block)["hard"] == 1 and years_of(block)["hard_beat"] == 1


def test_the_baseline_must_be_one_of_the_arms():
    with pytest.raises(ValueError, match="baseline"):
        ru.evaluate(RULE, {"A": history([UP] * 6)})


# --- words without a pass ---------------------------------------------------------------------------


def test_no_counted_year_is_no_verdict():
    rule = {**RULE, "min_n": 5, "years": {**RULE["years"], "min_trades": 60}}
    block = judge({"A": history([UP] * 6)}, rule)
    assert years_of(block)["counted"] == 0 and block["verdict"]["A"] == ck.NO_VERDICT
    assert study_run.with_reasons(block)["arms"]["A"]["why"] == "no year held enough trades to count"


def test_a_history_that_fails_its_bars_fails_and_its_years_are_still_shown():
    block = judge({"A": history([DOWN] * 6)})
    a = block["arms"]["A"]
    assert a["verdict"] == ck.FAIL and "capital" in a["history"]["failed"] and "failed" not in a
    assert years_of(block)["counted"] == 6


def test_holm_reads_the_history_p():
    rule = {**RULE, "holm": {"alpha": 0.05, "bars": ["capital"]}}
    block = judge({"A": history([UP] * 6)}, rule)
    assert block["arms"]["A"]["holm"]["ok"] is True and block["holm_alpha"] == 0.05


WEAK = history([0.0005] * 6, sd=0.0015)  # passes every bar at a p near 1e-7


def test_holm_turns_a_history_pass_it_refuses_into_a_fail():
    rule = {**RULE, "holm": {"alpha": 1e-9, "bars": ["capital"]}}
    block = judge({"A": history([UP] * 6), "B": WEAK}, rule)
    b = block["arms"]["B"]
    assert (
        b["holm"]["ok"] is False and b["history"]["verdict"] == ck.FAIL and "holm" in b["history"]["failed"]
    )
    assert b["verdict"] == ck.FAIL and "failed" not in b
    assert block["verdict"]["A"] == ck.PASS


def test_holms_p_is_the_largest_of_the_named_bars():
    part = {"bars": {"capital": {"p": 0.01}, "delta": {"p": 0.04}, "tail": {}}}
    assert ru._holm_p(part, ["capital", "delta"]) == 0.04
    assert ru._holm_p(part, ["capital", "tail"]) == 1.0


def test_coverage_reads_the_history_summed_over_its_years_and_never_the_forward_part():
    rule = {**RULE, "coverage": {"max_skipped_share": 0.10}}
    hist = history([UP] * 6)
    forward = [r for r in year(2026, UP) if r["date"] >= DECLARED]
    days, later = [r["date"] for r in hist], [r["date"] for r in forward]
    late = [d for d in days if d >= "2024-01-01"]
    coverage = {
        "control": {"eligible": [], "skipped": []},
        "at": {"eligible": days + later, "skipped": late[:30] + later},  # 30 of 300: at the floor
        "over": {"eligible": days, "skipped": late[:31]},  # 31 of 300, all in the last two years
        "lost": {"eligible": days, "skipped": days},
    }
    arms = {"control": CONTROL, "at": hist + forward, "over": hist, "lost": history([DOWN] * 6)}
    block = ru.evaluate(rule, arms, coverage=coverage)
    assert block["verdict"] == {"control": ck.PASS, "at": ck.PASS, "over": ck.NO_VERDICT, "lost": ck.FAIL}
    assert block["arms"]["over"]["history"]["why"] == ru.UNPRICED
    assert block["coverage"]["at"][len(block["splits"])] == {"eligible": len(later), "skipped": len(later)}
    assert block["coverage"]["over"][4] == {"eligible": 50, "skipped": 31}


def test_coverage_over_the_history_floors_an_arm():
    rule = {**RULE, "coverage": {"max_skipped_share": 0.10}}
    days = [r["date"] for r in CONTROL]
    coverage = {
        "control": {"eligible": days, "skipped": []},
        "A": {"eligible": days, "skipped": days[: len(days) // 5]},
    }
    block = ru.evaluate(rule, {"control": CONTROL, "A": history([UP] * 6)}, coverage=coverage)
    assert block["verdict"] == {"control": ck.PASS, "A": ck.NO_VERDICT}
    assert block["arms"]["A"]["history"]["why"] == ru.UNPRICED


# --- the forward reference --------------------------------------------------------------------------


def test_the_forward_reference_is_the_historys_net_over_bills_per_session_traded():
    rows = [
        {"date": "2024-01-05", "net": 3.0, "bp": 10.0, "days": 7, "rate": 0.0},
        {"date": "2024-01-05", "net": 1.0, "bp": 10.0, "days": 7, "rate": 0.0},
        {"date": "2024-01-12", "net": 2.0, "bp": 365.0, "days": 1, "rate": 1.0},
    ]
    assert ru.session_excess(rows) == [4.0, 1.0]
    twice = history([UP] * 6) + history([UP] * 6, seed=2)  # two trades every session
    forward = [{**r, "net": 100.0} for r in year(2026, UP) if r["date"] >= DECLARED]
    ref = judge({"A": twice + forward})["arms"]["A"]["reference"]
    assert ref["n"] == 300 and 0 < ref["mean"] < 0.01 and ref["sd"] > 0


# --- why --------------------------------------------------------------------------------------------


def test_a_yearly_arm_says_why_in_years():
    passed = study_run.with_reasons(judge({"A": history([UP, UP, DOWN, UP, UP, DOWN])}))["arms"]["A"]["why"]
    assert passed == "the history passed the declared bars and beat bills in 4 of 6 years"
    block = ru.evaluate(RULE, {"control": LOSING_CONTROL, "A": history([UP, DOWN, UP, DOWN, UP, UP])})
    failed = study_run.with_reasons(block)["arms"]["A"]["why"]
    assert failed == "beat bills in 4 of 6 years and in 0 of its 2 hard years"
    lost = study_run.with_reasons(judge({"A": history([DOWN] * 6)}))["arms"]["A"]["why"]
    assert lost.startswith("the history failed on capital")


@pytest.mark.parametrize(
    "hist, said",
    [
        (
            {"verdict": ck.NO_VERDICT, "why": "too many entries unpriced"},
            "the history: too many entries unpriced",
        ),
        (
            {
                "verdict": ck.NO_VERDICT,
                "bars": {"capital": {"verdict": ck.NO_VERDICT, "why": "40 trades, under 80"}},
            },
            "the history: 40 trades, under 80",
        ),
        ({"verdict": ck.NO_VERDICT, "bars": {}}, "the history: too little to judge"),
        ({"verdict": ck.FAIL, "failed": []}, "the history failed on the declared bars"),
    ],
)
def test_a_yearly_arm_without_a_history_pass_says_what_its_history_found(hist, said):
    arm = {"n": 1, "history": hist, "years": {}, "parts": [], "verdict": hist["verdict"]}
    assert study_run.with_reasons({"arms": {"A": arm}})["arms"]["A"]["why"] == said


# --- the forward window ------------------------------------------------------------------------------


def weekdays(first, n):
    d, out = date.fromisoformat(first), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


STORED = weekdays("2025-12-01", 200)  # some before the declaration, the rest after it
AFTER = [s for s in STORED if s >= DECLARED]


def trade(day, net=0.001):
    return {"date": day, "net": net, "bp": 1.0, "days": 1, "rate": 0.0}


def forward_part(later, sessions=STORED, rule=RULE):
    block = ru.evaluate(rule, {"control": CONTROL, "A": history([UP] * 6) + later}, sessions=sessions)
    return block["arms"]["A"]["parts"][-1]


def test_the_window_closes_at_the_declared_count_of_stored_sessions_once_the_trades_are_there():
    later = [trade(d) for d in AFTER[:60:2]]  # every other session: 15 trades by the 30th
    part = forward_part(later)
    assert part["stored"] == len(AFTER) and part["verdict"] == ru.NOT_READ and part["n"] == len(later)
    w = part["window"]
    assert (w["through"], w["sessions"], w["n"]) == (AFTER[39], 40, 20)
    assert w["values"] == pytest.approx([0.001] * 20)


def test_the_window_waits_for_the_declared_trades_past_the_declared_sessions():
    later = [trade(d) for d in AFTER[::10]]  # one trade every tenth session
    w = forward_part(later)["window"]
    assert (w["through"], w["sessions"], w["n"]) == (AFTER[90], 91, 10)


def test_no_window_until_the_stored_sessions_hold_it():
    later = [trade(d) for d in AFTER[:39]]
    part = forward_part(later, sessions=STORED[: STORED.index(AFTER[38]) + 1])
    assert part["stored"] == 39 and "window" not in part


def test_the_window_counts_only_sessions_from_the_declaration_on():
    w = forward_part([trade(d) for d in AFTER[:40]])["window"]
    assert w["through"] == AFTER[39]


def test_the_window_sums_a_sessions_trades_less_their_bills_like_the_reference():
    two = [
        trade(AFTER[0], 0.003),
        {**trade(AFTER[0], 0.001), "rate": 0.0365, "days": 5},
    ]  # a bill of half its net
    later = two + [trade(d) for d in AFTER[1:12]]
    w = forward_part(later, rule={**RULE, "years": {**RULE["years"], "forward": {**FORWARD, "sessions": 1}}})[
        "window"
    ]
    assert w["values"][0] == pytest.approx(0.0035) and len(w["values"]) == 9
    assert w["n"] == 10 and w["sessions"] == 9


def test_what_is_reported_beside_the_verdict_leaves_out_a_read_window():
    later = [trade(d) for d in AFTER[:40]]
    rows = history([UP] * 6) + later
    block = ru.evaluate(RULE, {"control": CONTROL, "A": rows}, sessions=STORED)
    assert "window" in block["arms"]["A"]["parts"][-1]
    kept = kit_reported.only_read(rows, kit_reported.read_parts(block)["A"], ru.cuts_of(block))
    assert kept == history([UP] * 6)


@pytest.mark.parametrize("sessions", [STORED, []])
def test_stored_sessions_go_with_a_yearly_rule_only(sessions):
    rule = {k: v for k, v in RULE.items() if k != "years"} | {"splits": [], "holdout_min_n": 30}
    with pytest.raises(ValueError, match="yearly"):
        ru.evaluate(rule, {"A": history([UP] * 6)}, sessions=sessions)


@pytest.mark.parametrize("sessions", [STORED + AFTER[:5] + STORED[:3], list(reversed(STORED))])
def test_stored_sessions_in_any_order_or_twice_close_the_same_window(sessions):
    later = [trade(d) for d in AFTER[:60:2]]
    part = forward_part(later, sessions=sessions)
    assert part["stored"] == len(AFTER) and part["window"] == forward_part(later)["window"]


def test_trades_in_any_order_close_the_same_window():
    later = [trade(d) for d in AFTER[::10]]
    shuffled = later[1::2] + later[::2]
    assert ru.forward_window(shuffled, AFTER, FORWARD)["through"] == AFTER[90]


def test_no_stored_session_is_said_and_no_sessions_given_leaves_the_part_as_it_was():
    later = [trade(d) for d in AFTER[:40]]
    part = forward_part(later, sessions=[])
    assert part["stored"] == 0 and "window" not in part
    plain = ru.evaluate(RULE, {"control": CONTROL, "A": history([UP] * 6) + later})["arms"]["A"]["parts"][-1]
    assert "stored" not in plain and "window" not in plain
