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

## The paired read

Each control trade opened from START is `paired` (its twin exists) or `undetermined` (no twin). An arm
row whose control is not in the read is listed as `unpaired`, never dropped. Closed pairs split by the
twin's exit: `changed` (it closed on `protect_breakeven`; twin net minus control net is the exit's
effect) and `same_exit` (every other pair; the difference is execution drift). The interval resamples
events (a symbol on a session), both trades of an event in one draw, with `verdict.py`'s seed and draws.

The verdict is `pending` until the control holds `entry_hypotheses.SAMPLE_EVENTS` closed events from
START. Then it is `pass` when the changed pairs' net difference is positive **and** the arm's net over
capital at risk beats the control's over the closed pairs, else `fail`, naming the reading that
decided. The read changes nothing.

`python -m cherrypick.earnings.exit_arm [--db PATH]` prints it as JSON.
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


# --------------------------------------------------------------------------- the paired read
def read(conn, strategy: str = "iron_condor") -> dict:
    """The arm against its control, pair by pair, from START (module docstring). Reads, never writes."""
    import random

    from .entry_hypotheses import SAMPLE_EVENTS
    from .verdict import BOOTSTRAP_DRAWS, BOOTSTRAP_SEED, CI_LEVEL, _quantile, event_of, net_of, session_of

    def rows(arm: str) -> list[dict]:
        got = [dict(r) for r in conn.execute("SELECT * FROM trades WHERE arm = ? ORDER BY opened_at", (arm,))]
        return [t for t in got if (session_of(t.get("opened_at")) or "") >= START]

    def closed(ts: list[dict]) -> list[dict]:
        return [t for t in ts if t.get("status") == "closed"]

    def ror(ts: list[dict]) -> float | None:
        cap = sum(float(t.get("capital_at_risk") or 0.0) for t in ts)
        return round(sum(net_of(t) for t in ts) / cap * 100, 2) if cap > 0 else None

    prefix = f"exit-{EXIT}-"
    control, arm = rows(f"strat_test:{strategy}"), rows(tag(strategy))
    twins = {t["order_id"]: t for t in arm}
    control_ids = {t["order_id"] for t in control}
    paired = [t for t in control if f"{prefix}{t['order_id']}" in twins]
    undetermined = [t["order_id"] for t in control if f"{prefix}{t['order_id']}" not in twins]
    unpaired = [
        t["order_id"]
        for t in arm
        if not t["order_id"].startswith(prefix) or t["order_id"][len(prefix) :] not in control_ids
    ]

    # Closed pairs, split by the twin's exit; per-event difference (twin net minus control net).
    split = {"changed": {"pairs": 0, "net_difference": 0.0}, "same_exit": {"pairs": 0, "net_difference": 0.0}}
    diffs: dict = {}
    closed_controls, closed_twins = [], []
    for t in closed(paired):
        twin = twins[f"{prefix}{t['order_id']}"]
        if twin.get("status") != "closed":
            continue
        d = net_of(twin) - net_of(t)
        side = split["changed" if twin.get("exit_reason") == EXIT_REASON else "same_exit"]
        side["pairs"] += 1
        side["net_difference"] += d
        diffs[event_of(t)] = diffs.get(event_of(t), 0.0) + d
        closed_controls.append(t)
        closed_twins.append(twin)
    for side in split.values():
        side["net_difference"] = round(side["net_difference"], 2)

    interval = None
    keys = sorted(diffs, key=lambda k: (k[0], k[1] or ""))
    if len(keys) >= 2:
        vals = [diffs[k] for k in keys]
        rng = random.Random(BOOTSTRAP_SEED)
        sums = sorted(sum(vals[rng.randrange(len(vals))] for _ in vals) for _ in range(BOOTSTRAP_DRAWS))
        tail = (1 - CI_LEVEL) / 2
        interval = [round(_quantile(sums, tail), 2), round(_quantile(sums, 1 - tail), 2)]

    control_closed = closed(control)
    events = len({event_of(t) for t in control_closed})
    control_ror, arm_ror = ror(closed_controls), ror(closed_twins)
    if events < SAMPLE_EVENTS:
        decision = {"status": "pending", "events": events, "needed": SAMPLE_EVENTS}
    elif split["changed"]["net_difference"] <= 0:
        decision = {"status": "fail", "events": events, "deciding": "exit_effect"}
    elif control_ror is None or arm_ror is None or arm_ror <= control_ror:
        decision = {"status": "fail", "events": events, "deciding": "net_over_capital_at_risk"}
    else:
        decision = {"status": "pass", "events": events, "deciding": "both"}

    return {
        "strategy": strategy,
        "arm": tag(strategy),
        "start": START,
        "classes": {"paired": len(paired), "undetermined": len(undetermined)},
        "undetermined": undetermined,
        "unpaired": unpaired,
        **split,
        "control": {"closed": len(control_closed), "ror_pct_on_pairs": control_ror},
        "arm_on_pairs": {"closed": len(closed_twins), "ror_pct": arm_ror},
        "difference_interval": interval,
        "bootstrap": {"seed": BOOTSTRAP_SEED, "draws": BOOTSTRAP_DRAWS, "cluster": "symbol + open session"},
        "verdict": decision,
    }


def main(argv=None) -> int:
    """`python -m cherrypick.earnings.exit_arm [--db PATH]`

    Opens the ledger read-only before anything else, so a missing path raises and creates nothing.
    """
    import argparse
    import json
    import sqlite3

    from . import paths as _paths

    ap = argparse.ArgumentParser(prog="exit-arm", description="the exit arm against its control")
    ap.add_argument("--db", help="paper ledger path")
    args = ap.parse_args(argv)
    path = args.db or str(_paths.data_path("paper_trades.db"))
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        out = read(conn)
    finally:
        conn.close()
    print(json.dumps({"ok": True, "result": out}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
