"""Draft a study's Result paragraph and register outcome from its verdict block (#1074).

A study on the kit writes one verdict block (`cherrypick.backtest.study.rule.evaluate`): per arm its
verdict, its parts (the design part, then each holdout, read only after a pass; or one part, the
whole run, for a study judged once) and each part's bars. This turns that block into the study's
`- **Result (...)**` paragraph and the register row's `status` and `outcome`, in words only: which arms
passed, which bars failed, how far the holdouts were read. It writes nothing itself. The research
queue writes the paragraph as the study's Result (`data/research/results/itemNN.md`) when it records
the study (`verdictstore`); `draft-verdict` prints it for a person to check against the declared
rule (`register-read-declared-rule`).

The licence forbids figures from a study in the repo, so the draft is built from words and the
block's verdicts alone, and `figures` refuses any number in it other than the item's own, the
declared split dates and the arms' names.
"""

from __future__ import annotations

import re

PASS, FAIL, NO_VERDICT, NOT_READ = "pass", "fail", "no verdict", "not read"
BAR_WORDS = {
    "capital": "the capital bar (the return on its buying power over the bill)",
    "tail": "the tail bar (a bad year earned back within a year)",
    "delta": "the delta bar (edge beyond its financed delta)",
}
STATUS = {PASS: "passed", FAIL: "failed", NO_VERDICT: "no_verdict"}
#: The register's status for a history pass under the yearly rule (#1771), and every status a recorded
#: result stands behind. Spelt here, the leaf the register, the recorder and the study times all import.
PROVISIONAL = "provisional"
RECORDED = (*STATUS.values(), PROVISIONAL)
YEARLY = "yearly"
#: A yearly history's no-verdict reasons that are not its trade floor, in the register's words
#: (`rule.UNPRICED`, spelt here since the orchestrator may not import the backtest).
UNJUDGED_WHY = {"too many entries unpriced": "too many of its entries could not be priced"}
NUMBER = re.compile(r"\d[\d.,]*")
ORDINALS = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth"}


def is_yearly(rule) -> bool:
    """Whether a study's rule is the kit's yearly rule (#1771), whose pass is a history pass, recorded
    `provisional` until the sessions after its declaration confirm it."""
    return isinstance(rule, dict) and rule.get("splits") == YEARLY


def status_for(word: str, rule) -> str:
    """The register status for a study's word: a pass under the yearly rule is `provisional`."""
    return PROVISIONAL if word == PASS and is_yearly(rule) else STATUS[word]


#: The tail bar's words for a rule that declares it at two years of mean net (`tail.max_ratio`).
TAIL_TWO_YEARS = "the tail bar (a bad year earned back within two years)"


def _two_years(rule) -> bool:
    tail = rule.get("tail") if isinstance(rule, dict) else None
    return isinstance(tail, dict) and tail.get("max_ratio") == 2.0


def _bars(failed: list, two_years: bool = False) -> str:
    words = {**BAR_WORDS, "tail": TAIL_TWO_YEARS} if two_years else BAR_WORDS
    return " and ".join(words.get(b, b) for b in failed) or "its bars"


def _yearly_words(arm: str, a: dict, two_years: bool = False) -> str:
    """A yearly arm in words: its history's bars, then its years (`rule._evaluate_yearly`)."""
    hist, years = a.get("history") or {}, a.get("years") or {}
    if hist.get("verdict") == FAIL:
        return f"`{arm}` fails {_bars(hist.get('failed') or [], two_years)} over the history"
    if hist.get("verdict") != PASS:
        why = UNJUDGED_WHY.get(hist.get("why"), "too few trades for its declared floor")
        return f"`{arm}` is no verdict: {why}"
    if not years.get("counted"):
        return f"`{arm}` is no verdict: no year held enough trades to count"
    head = f"`{arm}` passes the history's bars"
    if a.get("verdict") not in (PASS, FAIL):
        return f"{head} and is {a.get('verdict')}"
    if not years.get("majority"):
        return f"{head} but does not beat bills in most of its years"
    if years.get("hard_half") is False:
        return f"{head} but does not beat bills in half its hard years"
    hard = ", the hard ones included" if years.get("hard_half") else ""
    return f"{head} and beats bills in most of its years{hard}"


def _arm_words(arm: str, a: dict, yearly: bool = False, two_years: bool = False) -> str:
    if a.get("withheld"):
        return f"`{arm}` {WITHHELD}"
    if yearly:
        return _yearly_words(arm, a, two_years)
    parts = a.get("parts") or []
    word = a.get("verdict")
    if word == PASS:
        read = "every part" if len(parts) > 1 else "the whole run"
        unjudged = sorted({b for p in parts for b, v in (p.get("bars") or {}).items()
                           if v.get("verdict") == "not applicable"})  # fmt: skip
        if unjudged:
            names = " and ".join(f"the {b} bar" for b in unjudged)
            return f"`{arm}` passes every bar judged in {read} ({names} not judged)"
        return f"`{arm}` passes every bar in {read}"
    if word == NO_VERDICT:
        return f"`{arm}` is no verdict: too few trades for its declared floor"
    for i, p in enumerate(parts):
        if p.get("verdict") == FAIL:
            if len(parts) == 1:  # one part (`splits: []`): judged once on the whole run
                where = "the whole run"
            else:
                where = "the design part" if i == 0 else f"the {ORDINALS.get(i, 'later')} holdout"
            return f"`{arm}` fails {_bars(p.get('failed', []), two_years)} in {where}"
    return f"`{arm}` is {word}"


def study_word(block: dict) -> str:
    words = list((block.get("verdict") or {}).values())
    if words and all(w == PASS for w in words):
        return PASS
    if PASS in words:
        return PASS  # one arm passing is a pass for the item, its arms named
    if FAIL in words:
        return FAIL
    return NO_VERDICT


WITHHELD = "is no verdict by the study's own rule, not its bars (its reason is in the result)"


def _withheld(block: dict) -> set[str]:
    """Arms the study's own verdict calls no verdict though the kit judged their bars: a floor the
    study declares beyond the kit's (too few defended sessions, a walk that did not reproduce)."""
    words = block.get("verdict") or {}
    arms = block.get("arms") or {}
    judged = {a for a, b in arms.items() if (b or {}).get("verdict") not in (None, NO_VERDICT)}
    return {a for a, w in words.items() if w == NO_VERDICT and a in judged}


def draft(item: int, block: dict, *, day: str, provisional: bool, results_dir: str) -> dict:
    """The Result paragraph, the register status and outcome, and any figure the check found."""
    withheld = _withheld(block)
    arms = {a: ({**b, "verdict": NO_VERDICT, "withheld": True} if a in withheld else b)
            for a, b in (block.get("arms") or {}).items()}  # fmt: skip
    word = study_word(block)
    yearly = is_yearly(block.get("rule"))
    two = _two_years(block.get("rule"))
    passed = sorted(a for a, b in arms.items() if b.get("verdict") == PASS)
    head = {
        PASS: f"{'history pass' if yearly else 'pass'}, {', '.join(f'`{a}`' for a in passed)}",
        FAIL: "fail, every arm",
        NO_VERDICT: "no verdict",
    }
    tag = f"{day}, provisional" if provisional and not yearly else day
    lines = [f"- **Result ({tag}): {head[word]}.**"]
    for arm, a in sorted(arms.items()):
        unread = any(p.get("verdict") == NOT_READ for p in a.get("parts", []))
        if yearly:
            tail = "; the sessions after its declaration are read forward" if a.get("verdict") == PASS else ""
        else:
            tail = "; the holdouts after it are not read" if unread else ""
        lines.append(f"  {_arm_words(arm, a, yearly, two)}{tail}.")
    lines.append(f"  Every figure is in the local result (`{results_dir}`).")
    paragraph = "\n".join(lines)
    outcome = "; ".join(_arm_words(arm, a, yearly, two) for arm, a in sorted(arms.items()))
    if provisional and not yearly:  # a yearly pass is the `provisional` status, never this older word
        outcome = f"provisional: {outcome}"
    allowed = allowed_words(item, block, day)
    return {
        "status": status_for(word, block.get("rule")),
        "paragraph": paragraph,
        "outcome": outcome,
        "figures": figures(paragraph + "\n" + outcome, allowed),
    }


def allowed_words(item: int, block: dict, day: str) -> set[str]:
    """What the figure check lets through: the item, the dates the run was cut at (a yearly block's
    own `splits`, else its rule's list), the arms' names and the day."""
    listed = (block.get("rule") or {}).get("splits", [])
    cuts = block.get("splits", []) if listed == "yearly" else listed
    return {str(item), *cuts, *(block.get("arms") or {}), *day.split("-"), day}


def figures(text: str, allowed: set[str]) -> list[str]:
    """Numbers in `text` that are not allowed: the draft must carry no study figure."""
    cleaned = text
    for a in sorted(allowed, key=len, reverse=True):
        cleaned = cleaned.replace(a, " ")
    return NUMBER.findall(cleaned)
