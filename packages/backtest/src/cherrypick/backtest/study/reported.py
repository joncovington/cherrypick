"""What a study reports beside its verdict covers only the parts that verdict read.

`rule.evaluate` judges a run cut at the declared splits and marks a later part "not read" when the
design does not pass, so the kit's own block never shows that part. Everything else a study writes
beside it (breakdowns by year or band, other fills, neighbouring settings, a placebo, worst trades, a
planned MDE) is the study's own, and a figure computed over every row shows the holdout the verdict
left unread. A study cuts each of those through `only_read` with the parts `read_parts` names, so an
unread holdout stays unseen, and a holdout a design pass opened is reported with the rest.

Copied from item 110's script (`weekend_put_spread_item110.py`), which keeps its own copy; the test
pins the two to the same answers.
"""

from __future__ import annotations

from .rule import NOT_READ


def part_of(day: str, splits: list[str]) -> int:
    """The index of the part `day` falls in: 0 before the first split, 1 from it, and so on."""
    return sum(1 for s in splits if day >= s)


def read_parts(block: dict) -> dict[str, set[int]]:
    """Each arm's parts the verdict read, from the kit's block (after any gate the study adds)."""
    return {
        arm: {i for i, p in enumerate(b["parts"]) if p.get("verdict") != NOT_READ}
        for arm, b in block["arms"].items()
    }


def only_read(rows: list[dict], parts: set[int], splits: list[str]) -> list[dict]:
    """The rows dated in a part the verdict read, so nothing reported shows a holdout it did not read."""
    return [r for r in rows if part_of(r["date"], splits) in parts]
