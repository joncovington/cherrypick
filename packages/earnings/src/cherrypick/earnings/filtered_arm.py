"""The filtered arm (#2110): the season review's entry filters run as a paper arm of their own.

Beside each `strat_test:<strategy>` control book for the iron condor and iron fly, the arm
`filtered:<strategy>` opens a twin of every control entry the filters keep, from START on:

- `iron_condor`: skip when `dispersion_ge_0.10` or `cheap_options` says skip.
- `iron_fly`: skip when `dispersion_ge_0.10` says skip.

The rule is `entry_hypotheses.HYPOTHESES`, never restated here. A covariate that is missing scores
None, which enters: only a declared predicate saying skip skips. The twin is the control's position
unchanged but for its order id and arm, so the arm differs from the control only by the trades it
leaves out. The arm is set apart from every pooled earnings figure (console, review); the control is
untouched whether the arm runs or not.
"""

from __future__ import annotations

import json

from cherrypick.core.registry import EARNINGS_FILTERED, EARNINGS_FILTERED_STRATEGIES

from . import entry_hypotheses

# The first session the arm may open anything, dated in code like STRAT_TEST_STARTS.
START = "2026-12-21"

# Strategy -> the declared hypotheses whose skip the arm applies.
RULES: dict[str, tuple[str, ...]] = {
    "iron_condor": ("dispersion_ge_0.10", "cheap_options"),
    "iron_fly": ("dispersion_ge_0.10",),
}
assert set(RULES) == set(EARNINGS_FILTERED_STRATEGIES)

_BY_NAME = {h.name: h for h in entry_hypotheses.HYPOTHESES}


def tag(strategy: str) -> str:
    """The arm's tag for one strategy."""
    return f"{EARNINGS_FILTERED}{strategy}"


def is_arm(arm: str | None) -> bool:
    """Whether a ledger arm is the filtered arm's."""
    return bool(arm) and arm.startswith(EARNINGS_FILTERED) and arm[len(EARNINGS_FILTERED) :] in RULES


def skips(strategy: str, row: dict) -> list[str]:
    """The names of the arm's hypotheses that skip this entry; empty means enter.

    `row` is a trade as the ledger stores it, or the control's save spec: `entry_context` may be a
    dict or its JSON, and both are read the same way the hypotheses read the stored row."""
    ctx = row.get("entry_context")
    stored = {**row, "entry_context": ctx if isinstance(ctx, str) or ctx is None else json.dumps(ctx)}
    return [name for name in RULES[strategy] if _BY_NAME[name].skips(stored) is True]


def applies(strategy: str, session: str) -> bool:
    """Whether the arm runs for this strategy on this session (an ISO date)."""
    return strategy in RULES and str(session) >= START


def twin_spec(save_spec: dict, strategy: str) -> dict:
    """The twin of a saved control entry: identical but for its order id and arm."""
    return {**save_spec, "order_id": f"filtered-{save_spec['order_id']}", "arm": tag(strategy)}
