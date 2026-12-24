"""Which of tonight's paper condors the live path would trade: a pure read of rows already on file.

No I/O, no clock, no broker. The candidates are the filtered arm's open iron condor twins of one
session (`filtered_arm.tag`), so the entry rule is that arm's and is never restated here. Live is
stricter than the arm in two ways, each a refusal with its reason: a rule that could not be scored
(the arm enters on a missing covariate), and a report time the calendar did not state.

What survives is ranked by the score the paper scan recorded, highest first, then held to limits the
forced-sampling paper arm does not have: dollars per trade, dollars in all, positions, and
`correlation_block_list`. A refused name's place goes to the next one down.

Every dollar figure is one contract's worst case at the **entry floor**, the lowest credit the order
may fill at, before fees: a lower credit loses more, so a cap checked at the mid could be broken by
the fill.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from cherrypick.earnings import entry_hypotheses, filtered_arm, live_orders, sizing
from cherrypick.earnings.live_orders import finite
from cherrypick.earnings.verdict import session_of

STRATEGY = "iron_condor"


@dataclass(frozen=True)
class Limits:
    """The live limits, all written by hand. A limit that does not read raises: it is never "no limit"."""

    max_trade_dollars: float
    max_total_dollars: float
    max_positions: int
    floor_share: float

    def __post_init__(self):
        problem = limits_problem(self)
        if problem:
            raise ValueError(problem)


def limits_problem(limits: Limits) -> str | None:
    """The first limit that does not read, or None."""
    for name in ("max_trade_dollars", "max_total_dollars", "floor_share"):
        value = getattr(limits, name)
        if not (finite(value) and value > 0):
            return f"{name} must be a positive number, not {value!r}"
    if limits.floor_share > 1:
        return "floor_share must be at most 1"
    count = limits.max_positions
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        return f"max_positions must be a whole number of at least 1, not {count!r}"
    return None


@dataclass(frozen=True)
class Exposure:
    """One open position or working entry, a working entry counted as if filled."""

    symbol: str
    worst_case: float


def is_candidate(row: dict, session: str) -> bool:
    """Whether a paper ledger row is the filtered arm's condor, open, from this session."""
    return (
        row.get("arm") == filtered_arm.tag(STRATEGY)
        and row.get("strategy") == STRATEGY
        and row.get("status") == "open"
        and session_of(row.get("opened_at")) == session
    )


def rule_refusal(row: dict) -> str | None:
    """Why the arm's rule refuses this row for live, or None. The arm opened it, so no rule should say
    skip; one that does is refused all the same."""
    for name, read in filtered_arm.rule_reads(STRATEGY, row).items():
        if read is None:
            return f"covariate_missing:{name}"
        if read:
            return f"rule_skips:{name}"
    return None


def timing_refusal(symbol: str, session: str, reviews: Iterable[dict]) -> str | None:
    """Why the report time is not good enough, or None. The paper scan writes a name's review after its
    trades, so a row with no review yet is unknown, not stated."""
    found = [
        r.get("timing_assumed")
        for r in reviews
        if r.get("symbol") == symbol and str(r.get("scan_date")) == session
    ]
    if any(found):
        return "timing_assumed"
    if not found or None in found:
        return "timing_unknown"
    return None


def worst_case(structure: dict, credit: float) -> float | None:
    """One contract's largest loss in dollars at `credit`, before fees (`sizing.per_contract_max_loss`)."""
    return sizing.per_contract_max_loss({**structure, "strategy": STRATEGY, "credit": credit}, {})


def cap_refusal(
    symbol: str, loss: float, held: list[Exposure], limits: Limits, block_list: list[list[str]]
) -> str | None:
    """The first live limit this name would break beside what is already held, or None."""
    if loss > limits.max_trade_dollars:
        return "trade_cap"
    if sum(h.worst_case for h in held) + loss > limits.max_total_dollars:
        return "total_cap"
    if len(held) >= limits.max_positions:
        return "position_cap"
    taken = {h.symbol for h in held}
    if symbol in taken:
        return "symbol_held"
    if any(symbol in group and taken & set(group) for group in block_list):
        return "correlation_block"
    return None


def _candidate(row: dict, session: str, reviews: list[dict], limits: Limits) -> dict:
    """The row as a priced candidate. ValueError, its text the reason, when it is not one."""
    refusal = rule_refusal(row) or timing_refusal(row["symbol"], session, reviews)
    if refusal:
        raise ValueError(refusal)
    score = entry_hypotheses._ctx(row).get("composite_score")
    if not finite(score):
        raise ValueError("no_score")
    try:
        structure = live_orders.condor(row.get("legs_json"))
        floor = live_orders.entry_floor(row.get("entry_credit"), limits.floor_share)
    except ValueError as exc:
        raise ValueError(f"malformed: {exc}") from exc
    loss = worst_case(structure, floor)
    if not (finite(loss) and loss > 0):
        raise ValueError("no_worst_case")
    return {
        "twin_order_id": row["order_id"],
        "symbol": row["symbol"],
        "expiration": structure["expiration"],
        "legs": structure["legs"],
        "twin_credit": float(row["entry_credit"]),
        "floor": floor,
        "worst_case": round(loss, 2),
        "score": float(score),
    }


def select(
    rows: Iterable[dict],
    reviews: Iterable[dict],
    session: str,
    *,
    limits: Limits,
    held: Iterable[Exposure] = (),
    block_list: list[list[str]] | None = None,
) -> dict:
    """`selected`, in the order to enter them, and `refused`, each with its reason (module docstring)."""
    reviews, held = list(reviews), list(held)
    priced, refused = [], []
    for row in rows:
        if not is_candidate(row, session):
            continue
        try:
            priced.append(_candidate(row, session, reviews, limits))
        except ValueError as exc:
            refused.append({"twin_order_id": row["order_id"], "symbol": row["symbol"], "reason": str(exc)})
    selected = []
    for c in sorted(priced, key=lambda c: (-c["score"], c["symbol"])):
        reason = cap_refusal(c["symbol"], c["worst_case"], held, limits, block_list or [])
        if reason:
            refused.append({**c, "reason": reason})
            continue
        selected.append(c)
        held.append(Exposure(c["symbol"], c["worst_case"]))
    return {"selected": selected, "refused": refused}
