"""The exit arm: the condor's entries again, with the protect-breakeven exit added.

Beside the `strat_test:iron_condor` control the arm `exit:protect-breakeven:iron_condor` opens a twin
of every control entry from START on: the control's position unchanged but for its order id and arm,
whatever the filtered arm decides. It is managed exactly as the control is, with one exit more, applied
last: once an executable mark has captured half the condor's profit target (as a share of credit), a
later executable mark at or below breakeven closes it (`protect_breakeven`). Any rule the control
would close on wins the tick, so the arm differs from the control by that exit alone.

The trailing rule is `trail_closes`, one pure function. `exit_replay` replays the same function over
recorded marks, and the loop applies it forward, so the arm tests the rule the replay found.
"Executable" is `executable`: a mark after the entry session, at or after the execution window's
start. The arming state is never held: each tick derives it from the position's recorded marks.

The arm is set apart from every pooled earnings figure (core.registry, the console, review); the
control is untouched whether the arm runs or not.
"""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from cherrypick.core.registry import EARNINGS_EXIT, EARNINGS_EXIT_ARMS

from . import scanner

ET = ZoneInfo("America/New_York")

# The first session the arm may open anything, dated in code like the filtered arm's START.
START = "2026-12-21"

EXIT = "protect-breakeven"
EXIT_REASON = "protect_breakeven"
STRATEGIES: tuple[str, ...] = EARNINGS_EXIT_ARMS[EXIT]

# Trailing policies, as fractions of the best share of credit seen since arming: the floor a later
# executable mark closes at. Breakeven is 0. `exit_replay.POLICIES` names its trail policies by these.
TRAIL_FLOORS: dict[str, float] = {"protect-breakeven": 0.0, "protect-half": 0.5}


def tag(strategy: str) -> str:
    """The arm's tag for one strategy."""
    return f"{EARNINGS_EXIT}{EXIT}:{strategy}"


def is_arm(arm: str | None) -> bool:
    """Whether a ledger arm is this exit arm's."""
    return bool(arm) and arm in {tag(s) for s in STRATEGIES}


def applies(strategy: str, session: str) -> bool:
    """Whether the arm runs for this strategy on this session (an ISO date)."""
    return strategy in STRATEGIES and str(session) >= START


def twin_spec(save_spec: dict, strategy: str) -> dict:
    """The twin of a saved control entry: identical but for its order id and arm."""
    return {**save_spec, "order_id": f"exit-{EXIT}-{save_spec['order_id']}", "arm": tag(strategy)}


# --------------------------------------------------------------------------- the rule
def target_pct(strategy: str, config: dict) -> float:
    """The strategy's configured profit target as a share of credit, the value its exit reads."""
    cfg = (config.get("strategies") or {}).get(strategy) or {}
    return float(cfg.get("profit_target_pct", scanner.CREDIT_EXIT_DEFAULTS["profit_target_pct"]))


def share_of_credit(credit: float, exit_debit: float) -> float:
    """What closing at `exit_debit` keeps of the credit taken, as a share of it."""
    return (credit - exit_debit) / credit


def executable(session_date: str | None, marked_at: float, entry_session: str | None, window: time) -> bool:
    """Whether a mark is one a rule may act on: not in the entry session, and at or after the
    execution window's start (ET)."""
    if session_date == entry_session:
        return False
    return datetime.fromtimestamp(float(marked_at), ET).time() >= window


def trail_state(shares: list[float], target: float, floor: float) -> dict:
    """The trailing rule on a position's executable shares of credit, in time order, the last the one
    being decided: whether it closes, and the arming behind the answer.

    Arms at the first share at or above half the `target` (that share cannot itself close); from then on
    the floor is `floor` times the best share seen, the current one included, and a share at or below it
    closes. `floor` 0 is breakeven."""
    arming = target / 2
    peak = armed_at = None
    for i, share in enumerate(shares[:-1]):
        if peak is None:
            if share >= arming:
                peak, armed_at = share, i
        else:
            peak = max(peak, share)
    out = {"closes": False, "arming": arming, "armed_at": armed_at, "share": shares[-1] if shares else None}
    if peak is None or not shares:
        return out
    last = shares[-1]
    level = 0.0 if floor == 0.0 else max(peak, last) * floor
    return {**out, "closes": last <= level, "floor": level}


def trail_closes(shares: list[float], target: float, floor: float) -> bool:
    """`trail_state(...)["closes"]`: the one definition the loop and the replay both apply."""
    return trail_state(shares, target, floor)["closes"]
