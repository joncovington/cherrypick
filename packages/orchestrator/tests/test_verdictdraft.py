"""#1074: a verdict block becomes a Result paragraph and a register outcome in words, with no study
figure in either."""

from __future__ import annotations

from cherrypick.orchestrator import verdictdraft as vd


def _part(verdict, failed=(), n=120, mean=0.0123):
    bars = {"capital": {"verdict": "pass", "n": n, "mean": mean, "t": 2.71}}
    return {
        "from": None,
        "before": "2021-06-01",
        "n": n,
        "verdict": verdict,
        "failed": list(failed),
        "bars": bars,
    }


BLOCK = {
    "rule": {"splits": ["2021-06-01"]},
    "arms": {
        "cash": {"n": 160, "verdict": "fail",
                 "parts": [_part("fail", ["capital", "tail"]), {"n": 40, "verdict": "not read"}]},
        "margin": {"n": 160, "verdict": "pass", "parts": [_part("pass"), _part("pass", n=40)]},
    },
    "verdict": {"cash": "fail", "margin": "pass"},
}  # fmt: skip


def _draft(block=BLOCK, provisional=False):
    return vd.draft(77, block, day="2026-11-14", provisional=provisional,
                    results_dir="~/.cherrypick/data/backtest/results/research/item77/")  # fmt: skip


def test_a_passing_arm_makes_the_item_a_pass_and_is_named():
    d = _draft()
    assert d["status"] == "passed"
    assert d["paragraph"].startswith("- **Result (2026-11-14): pass, `margin`.**")


def test_each_arm_says_which_bars_failed_where_and_what_was_not_read():
    p = _draft()["paragraph"]
    assert "`cash` fails the capital bar" in p and "the tail bar" in p and "in the design part" in p
    assert "the holdouts after it are not read" in p
    assert "`margin` passes every bar in every part" in p


def test_no_figure_from_the_block_reaches_the_draft():
    d = _draft()
    text = d["paragraph"] + d["outcome"]
    assert "0.0123" not in text and "2.71" not in text and "120" not in text
    assert d["figures"] == []


def test_the_figure_check_catches_a_number_and_allows_the_item_dates_and_arms():
    allowed = {"77", "2021-06-01", "n3"}
    assert vd.figures("item 77 split 2021-06-01, arm n3", allowed) == []
    assert vd.figures("mean 0.42 over 1,200 trades", allowed) == ["0.42", "1,200"]


def test_a_failing_holdout_and_a_provisional_verdict_read_so():
    block = {
        "rule": {"splits": ["2021-06-01"]},
        "arms": {"a": {"n": 9, "verdict": "fail", "parts": [_part("pass"), _part("fail", ["delta"])]}},
        "verdict": {"a": "fail"},
    }
    d = _draft(block, provisional=True)
    assert d["status"] == "failed" and "(2026-11-14, provisional): fail, every arm." in d["paragraph"]
    assert "fails the delta bar (edge beyond its financed delta) in the first holdout" in d["paragraph"]
    assert d["outcome"].startswith("provisional: ") and d["figures"] == []


def test_a_yearly_blocks_cut_dates_are_allowed_and_its_rules_word_is_not_spelt_out():
    block = {"rule": {"splits": "yearly"}, "splits": ["2025-01-01", "2026-03-02"], "arms": {"A": {}}}
    assert vd.allowed_words(9, block, "2026-12-05") == {
        "9", "2025-01-01", "2026-03-02", "A", "2026", "12", "05", "2026-12-05",
    }  # fmt: skip


def test_a_listed_blocks_own_splits_key_is_not_taken_for_its_cuts():
    block = {"rule": {"splits": ["2021-06-01"]}, "splits": ["1999-01-01"], "arms": {}}
    assert vd.allowed_words(9, block, "2026-12-05") == {"9", "2021-06-01", "2026", "12", "05", "2026-12-05"}


def test_a_study_judged_once_on_its_whole_run_says_so_not_design():
    # A holdout-only study (`splits: []`) has one part: it is the whole run, not a design part.
    one = {
        "rule": {"splits": []},
        "arms": {"hold": {"n": 120, "verdict": "fail", "parts": [_part("fail", ["capital", "tail"])]}},
        "verdict": {"hold": "fail"},
    }
    p = _draft(one)["paragraph"]
    assert "`hold` fails the capital bar" in p and "in the whole run" in p
    assert "design" not in p


def test_a_pass_names_the_bars_it_was_not_judged_on():
    part = {"from": None, "before": None, "n": 80, "verdict": "pass", "failed": [],
            "bars": {"capital": {"verdict": "pass"}, "tail": {"verdict": "not applicable"},
                     "delta": {"verdict": "pass"}}}  # fmt: skip
    block = {"verdict": {"otm": "pass"}, "arms": {"otm": {"n": 80, "parts": [part], "verdict": "pass"}}}
    p = _draft(block)["paragraph"]
    assert "`otm` passes every bar judged in the whole run (the tail bar not judged)" in p


def test_the_tail_bar_is_worded_at_the_bar_the_rule_declares():
    assert "a bad year earned back within a year" in _draft()["paragraph"]
    two = {**BLOCK, "rule": {**BLOCK["rule"], "tail": {"max_ratio": 2.0}}}
    d = _draft(two)
    assert "a bad year earned back within two years" in d["paragraph"]
    assert "a bad year earned back within two years" in d["outcome"]
    assert "within a year" not in d["paragraph"] and d["figures"] == []


def test_an_arm_the_study_withheld_is_no_verdict_not_a_bar_failure():
    # item 168: the kit failed the bars, but the study's own floor (too few defended sessions)
    # made the arm no verdict; the draft must not word it as a bar failure.
    block = {
        "rule": {"splits": []},
        "arms": {"chris": {"n": 1178, "verdict": "fail", "why": "35 sessions defended, under 100",
                           "parts": [{**_part("fail", ["capital", "tail"]), "before": None}]}},
        "verdict": {"chris": "no verdict"},
    }  # fmt: skip
    out = _draft(block)
    assert out["status"] == "no_verdict"
    assert "fails" not in out["paragraph"] and "fails" not in out["outcome"]
    assert "`chris` is no verdict by the study's own rule" in out["outcome"]
    assert out["figures"] == []
