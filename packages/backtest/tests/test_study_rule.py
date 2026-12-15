"""The declared rule as data (#1069): checked strictly, read without importing, one run cut at its
splits, a holdout read only after a pass, and the verdict block's trade counts. Invented trades."""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rule as ru

RULE = {
    "t_bar": 2.0,
    "min_n": 80,
    "holdout_min_n": 30,
    "tail": {"per_year": "sample", "resamples": 2000, "seed": 7},
    "delta": False,
    "splits": ["2021-01-01"],
}


def weekly(start, n, draw, seed=1):
    rng = random.Random(seed)
    d0 = date.fromisoformat(start)
    return [
        {
            "date": (d0 + timedelta(days=7 * i)).isoformat(),
            "net": draw(rng),
            "bp": 1.0,
            "days": 7,
            "rate": 0.0,
        }
        for i in range(n)
    ]


def good(r):
    return r.gauss(0.004, 0.002)


def bad(r):
    return r.gauss(-0.001, 0.002)


def test_one_run_is_cut_at_the_split_by_entry_date():
    rows = weekly("2020-11-06", 20, good)
    design, holdout = ru.cut(rows, ["2021-01-01"])
    assert all(r["date"] < "2021-01-01" for r in design) and all(r["date"] >= "2021-01-01" for r in holdout)
    assert len(design) + len(holdout) == 20 and len(ru.cut(rows, [])) == 1


def test_a_pass_in_both_parts_passes_and_counts_every_trade():
    rows = weekly("2018-01-05", 156, good) + weekly("2021-01-01", 60, good, seed=2)
    out = ru.evaluate(RULE, {"A": rows})
    assert out["verdict"] == {"A": ck.PASS} and out["arms"]["A"]["n"] == 216
    assert [p["verdict"] for p in out["arms"]["A"]["parts"]] == [ck.PASS, ck.PASS]


def test_a_design_fail_leaves_the_holdout_unread():
    rows = weekly("2018-01-05", 156, bad) + weekly("2021-01-01", 60, good, seed=2)
    a = ru.evaluate(RULE, {"A": rows})["arms"]["A"]
    assert a["verdict"] == ck.FAIL and a["parts"][1]["verdict"] == ru.NOT_READ and "bars" not in a["parts"][1]


def test_a_holdout_that_fails_fails_the_arm():
    rows = weekly("2018-01-05", 156, good) + weekly("2021-01-01", 60, bad, seed=2)
    assert ru.evaluate(RULE, {"A": rows})["verdict"] == {"A": ck.FAIL}


def test_several_splits_read_in_order_and_stop_at_the_first_fail():
    rule = {**RULE, "splits": ["2020-01-01", "2021-01-01", "2022-01-01"]}
    rows = (weekly("2018-01-05", 104, good) + weekly("2020-01-03", 52, good, seed=2)
            + weekly("2021-01-01", 52, bad, seed=3) + weekly("2022-01-07", 52, good, seed=4))  # fmt: skip
    parts = ru.evaluate(rule, {"A": rows})["arms"]["A"]["parts"]
    assert [p["verdict"] for p in parts] == [ck.PASS, ck.PASS, ck.FAIL, ru.NOT_READ]
    assert parts[1]["from"] == "2020-01-01" and parts[1]["before"] == "2021-01-01"


def test_a_crash_inside_a_short_holdout_still_fails_the_tail_bar():
    # 60 holdout trades are under the bootstrap's floor alone; read with the design they are not, and a
    # crash in them shows. Capital still reads the holdout alone.
    crash = weekly("2021-01-01", 60, lambda r: -0.25 if r.random() < 0.05 else 0.006, seed=9)
    rows = weekly("2018-01-05", 156, good) + crash
    hold = ru.evaluate(RULE, {"A": rows})["arms"]["A"]["parts"][1]
    assert hold["bars"]["tail"]["reads"] == "so far" and hold["bars"]["tail"]["n"] == 216
    assert hold["bars"]["capital"]["n"] == 60 and "tail" in hold["failed"]


def test_an_arm_with_no_trades_is_counted_so_the_queue_can_fail_it():
    out = ru.evaluate(RULE, {"A": weekly("2018-01-05", 156, good), "B": []})
    assert out["arms"]["B"]["n"] == 0 and out["verdict"]["B"] == ck.NO_VERDICT
    assert ru.zero_trade_arms(out) == ["B"]
    assert ru.zero_trade_arms({"verdict": "fail"}) == []


def test_the_delta_bar_applies_when_declared():
    rows = [{**r, "financed": r["net"] + 0.001} for r in weekly("2018-01-05", 156, good)]
    out = ru.evaluate({**RULE, "delta": True, "splits": []}, {"A": rows})
    assert out["arms"]["A"]["parts"][0]["failed"] == ["delta"]


@pytest.mark.parametrize(
    "change, why",
    [
        ({"t_bar": None}, "missing"),
        ({"extra": 1}, "unknown"),
        ({"min_n": 0}, "whole number"),
        ({"tail": {"per_year": 40, "resamples": 10}}, "exactly"),
        ({"delta": "yes"}, "true or false"),
        ({"splits": ["2022-01-01", "2021-01-01"]}, "oldest first"),
        ({"splits": ["2021-13-01"]}, "month"),
    ],
)
def test_a_malformed_rule_is_refused(change, why):
    rule = {k: v for k, v in {**RULE, **change}.items() if v is not None}
    with pytest.raises(ru.BadRule, match=why):
        ru.check_rule(rule)


def test_no_splits_needs_no_holdout_floor_but_a_split_does():
    whole = {k: v for k, v in RULE.items() if k != "holdout_min_n"} | {"splits": []}
    assert ru.check_rule(whole)
    with pytest.raises(ru.BadRule, match="holdout_min_n"):
        ru.check_rule({k: v for k, v in RULE.items() if k != "holdout_min_n"})


def test_a_scripts_rule_is_read_without_importing_it(tmp_path):
    p = tmp_path / "x_item99.py"
    p.write_text(f"RULE = {RULE!r}\nraise SystemExit('never imported')\n", encoding="utf-8")
    assert ru.read_rule(p) == RULE
    q = tmp_path / "y_item99.py"
    q.write_text("RULE = dict(t_bar=2)\n", encoding="utf-8")
    with pytest.raises(ru.BadRule, match="literal"):
        ru.read_rule(q)
    (tmp_path / "z.py").write_text("X = 1\n", encoding="utf-8")
    assert ru.read_rule(tmp_path / "z.py") is None


# --------------------------------------------------------------------------- Holm and the coverage floor
# Each part's bars are stubbed from its rows (`p`, `v`), so a test fixes every arm's design p.
GATED = {**RULE, "delta": True, "holm": {"alpha": 0.05, "bars": ["capital", "delta"]}}
COVERED = {**RULE, "coverage": {"max_skipped_share": 0.10}}


def stub_rows(p_design, v_design="pass", v_holdout="pass"):
    return [
        {"date": "2020-06-01", "p": p_design, "v": v_design},
        {"date": "2021-06-01", "p": 0.01, "v": v_holdout},
    ]


@pytest.fixture
def judged(monkeypatch):
    seen = []

    def fake(rule, rows, min_n, so_far=None):
        seen.append(rows[0]["date"])
        p, v = rows[0]["p"], rows[0]["v"]
        bars = {"capital": {"p": p, "verdict": v}, "delta": {"p": p, "verdict": v}, "tail": {"verdict": v}}
        return {"verdict": v, "failed": ["capital"] if v == ck.FAIL else [], "bars": bars}

    monkeypatch.setattr(ru, "judge_part", fake)
    return seen


def test_holm_fails_both_arms_when_the_smaller_p_misses_half_alpha(judged):
    out = ru.evaluate(GATED, {"A": stub_rows(0.03), "B": stub_rows(0.04)})
    assert out["verdict"] == {"A": ck.FAIL, "B": ck.FAIL}
    assert out["arms"]["A"]["parts"][0]["failed"] == ["holm"]
    assert out["arms"]["A"]["parts"][1]["verdict"] == ru.NOT_READ
    assert out["arms"]["A"]["holm"] == {"p": 0.03, "ok": False} and out["holm_alpha"] == 0.05


def test_holm_passes_both_when_each_clears_its_step(judged):
    out = ru.evaluate(GATED, {"A": stub_rows(0.01), "B": stub_rows(0.04)})
    assert out["verdict"] == {"A": ck.PASS, "B": ck.PASS}


def test_holm_is_applied_before_any_holdout_is_read(judged):
    # A's design passes its bars but not Holm: its holdout never reaches the bars at all.
    ru.evaluate(GATED, {"A": stub_rows(0.06), "B": stub_rows(0.01)})
    assert judged == ["2020-06-01", "2020-06-01", "2021-06-01"]


def test_holm_counts_an_arm_with_no_p_as_one(judged):
    out = ru.evaluate(GATED, {"A": stub_rows(None, v_design=ck.NO_VERDICT), "B": stub_rows(0.02)})
    assert out["arms"]["A"]["holm"] == {"p": 1.0, "ok": False}
    assert out["verdict"] == {"A": ck.NO_VERDICT, "B": ck.PASS}


def cover(skipped_design=0, skipped_holdout=0):
    eligible = ["2020-06-01"] * 100 + ["2021-06-01"] * 90
    return {
        "eligible": eligible,
        "skipped": ["2020-06-01"] * skipped_design + ["2021-06-01"] * skipped_holdout,
    }


def test_coverage_makes_a_thin_part_no_verdict_and_leaves_its_holdout_unread(judged):
    out = ru.evaluate(COVERED, {"A": stub_rows(0.01)}, coverage={"A": cover(11)})
    assert out["verdict"] == {"A": ck.NO_VERDICT}
    assert out["arms"]["A"]["parts"][0]["why"] == ru.UNPRICED
    assert out["arms"]["A"]["parts"][1]["verdict"] == ru.NOT_READ
    assert out["coverage"]["A"] == {0: {"eligible": 100, "skipped": 11}, 1: {"eligible": 90, "skipped": 0}}
    assert ru.evaluate(COVERED, {"A": stub_rows(0.01)}, coverage={"A": cover(10)})["verdict"] == {
        "A": ck.PASS
    }


def test_coverage_is_judged_per_arm_and_per_part(judged):
    arms = {"A": stub_rows(0.01), "B": stub_rows(0.01)}
    out = ru.evaluate(COVERED, arms, coverage={"A": cover(), "B": cover(skipped_holdout=20)})
    assert out["verdict"] == {"A": ck.PASS, "B": ck.NO_VERDICT}
    assert out["arms"]["B"]["parts"][0]["verdict"] == ck.PASS
    assert out["arms"]["B"]["parts"][1]["why"] == ru.UNPRICED


def test_coverage_never_lifts_a_fail(judged):
    out = ru.evaluate(COVERED, {"A": stub_rows(0.01, v_design=ck.FAIL)}, coverage={"A": cover(50)})
    assert out["verdict"] == {"A": ck.FAIL}
    out = ru.evaluate(COVERED, {"A": stub_rows(0.01, v_holdout=ck.FAIL)}, coverage={"A": cover(0, 50)})
    assert out["verdict"] == {"A": ck.FAIL}


def test_a_rule_without_either_key_writes_neither(judged):
    out = ru.evaluate(RULE, {"A": stub_rows(0.01)})
    assert "holm_alpha" not in out and "coverage" not in out and "holm" not in out["arms"]["A"]


def test_coverage_counts_go_with_a_declared_floor_only():
    with pytest.raises(ValueError):
        ru.evaluate(COVERED, {"A": []})
    with pytest.raises(ValueError):
        ru.evaluate(RULE, {"A": []}, coverage={"A": cover()})
    with pytest.raises(ValueError):
        ru.evaluate(COVERED, {"A": [], "B": []}, coverage={"A": cover()})


@pytest.mark.parametrize(
    "extra",
    [
        {"holm": {"alpha": 0.05}},
        {"holm": {"alpha": 1.5, "bars": ["capital"]}},
        {"holm": {"alpha": 0.05, "bars": []}},
        {"holm": {"alpha": 0.05, "bars": ["tail"]}},
        {"holm": {"alpha": 0.05, "bars": ["delta"]}},  # RULE's delta bar does not apply
        {"coverage": {"max_skipped_share": 1.0}},
        {"coverage": {"share": 0.1}},
    ],
)
def test_a_malformed_holm_or_coverage_is_refused(extra):
    with pytest.raises(ru.BadRule):
        ru.check_rule({**RULE, **extra})


# --------------------------------------------------------------------------- the tail bar's multiple
def between(r):
    """Earns, with a 99th-percentile year drawdown between one and two years of its net."""
    return r.gauss(0.004, 0.03)


def at_two_years(rule=RULE):
    return {**rule, "tail": {**rule["tail"], "max_ratio": 2.0}}


def test_a_rule_declared_at_two_years_passes_what_one_year_fails():
    one = {**RULE, "splits": []}
    one.pop("holdout_min_n")
    rows = weekly("2010-01-01", 600, between)
    old = ru.evaluate(one, {"A": rows})
    tail = old["arms"]["A"]["parts"][0]["bars"]["tail"]
    assert tail["year_net"] < tail["drawdown_p99_year"] < 2 * tail["year_net"]
    assert old["verdict"] == {"A": ck.FAIL} and old["arms"]["A"]["parts"][0]["failed"] == ["tail"]
    new = ru.evaluate(at_two_years(one), {"A": rows})
    assert new["verdict"] == {"A": ck.PASS}


def test_the_block_echoes_the_rule_as_declared_with_or_without_the_multiple():
    rows = weekly("2018-01-05", 156, good) + weekly("2021-01-01", 60, good, seed=2)
    assert "max_ratio" not in ru.evaluate(RULE, {"A": rows})["rule"]["tail"]
    assert ru.evaluate(at_two_years(), {"A": rows})["rule"]["tail"]["max_ratio"] == 2.0


@pytest.mark.parametrize("value", [1.0, 1.5, 3, "2.0", None])
def test_the_multiple_has_one_spelling(value):
    with pytest.raises(ru.BadRule):
        ru.check_rule({**RULE, "tail": {**RULE["tail"], "max_ratio": value}})
    ru.check_rule(at_two_years())


# --------------------------------------------------------------------------- the boundary guard
REPO = __import__("pathlib").Path(__file__).resolve().parents[3]


def _script(folder, item, tail, extra=""):
    path = folder / f"some_study_item{item}.py"
    path.write_text(f'RULE = {{"t_bar": 2.0, "tail": {tail!r}}}\n{extra}', encoding="utf-8")
    return path


def test_every_script_declares_the_tail_bar_its_item_number_calls_for():
    folders = [REPO / "packages" / "backtest" / "scripts", REPO / "scripts"]
    scripts = [p for f in folders for p in sorted(f.glob("*_item*.py"))]
    assert len(scripts) > 100
    assert ru.tail_boundary_problems(scripts) == []


def test_the_boundary_guard_refuses_a_new_script_at_one_year_and_an_old_one_at_two(tmp_path):
    old, new = (
        {"per_year": 52, "resamples": 10, "seed": 1},
        {"per_year": 52, "resamples": 10, "seed": 1, "max_ratio": 2.0},
    )
    at, before = ru.TAIL_MAX_RATIO_FROM, ru.TAIL_MAX_RATIO_FROM - 1
    assert ru.tail_boundary_problems([_script(tmp_path, at, new), _script(tmp_path, before, old)]) == []
    late = ru.tail_boundary_problems([_script(tmp_path, at, old)])
    assert len(late) == 1 and f"item{at}" in late[0]
    early = ru.tail_boundary_problems([_script(tmp_path, before, new)])
    assert len(early) == 1 and f"item{before}" in early[0]


def test_the_boundary_guard_leaves_observations_and_forecasts_alone(tmp_path):
    old = {"per_year": 52, "resamples": 10, "seed": 1}
    at = ru.TAIL_MAX_RATIO_FROM
    assert ru.tail_boundary_problems([_script(tmp_path, at, old, "OBSERVATION = {}\n")]) == []
    forecast = tmp_path / f"a_forecast_item{at + 1}.py"
    forecast.write_text("FORECAST_RULE = {}\n", encoding="utf-8")
    assert ru.tail_boundary_problems([forecast]) == []
