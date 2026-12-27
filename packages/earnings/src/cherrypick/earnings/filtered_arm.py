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

## The paired read

Each control trade (`strat_test:<strategy>`) opened from `START` is classed by its twin:

- `kept`: the arm holds its twin (`filtered-<control id>`).
- `skipped`: no twin, and the arm's rule, run on the stored row, says skip.
- `undetermined`: no twin and no skip (a failed twin save, or the loop not running the arm).

An arm row whose control is not in the read is listed as `unpaired`, never dropped.

Two readings are kept apart. The **skip effect** is the control's net on the skipped trades: what the
arm avoided. The **pair drift** is the arm's net minus its control's on kept pairs: the two hold the
same position, so anything here is execution, not the filter. The interval resamples events (a symbol
on a session), with both arms' trades of one event in one draw, with `verdict.py`'s seed and draws.

The verdict is `pending` until the control holds `entry_hypotheses.SAMPLE_EVENTS` closed events from
the start. Then it is `pass` when the skipped trades' control net is negative **and** the arm's net over
capital at risk beats the control's, else `fail`, naming the reading that decided. A pass proposes the
gate and a fail retires the arm, each its own dated change; this module changes nothing.

The read opens the ledger read-only: no broker, and it writes nothing.

`python -m cherrypick.earnings.filtered_arm [--strategy X] [--db PATH]` prints it as JSON.
"""

from __future__ import annotations

import json
import random
import sqlite3

from cherrypick.core.registry import EARNINGS_FILTERED, EARNINGS_FILTERED_STRATEGIES

from . import entry_hypotheses
from .entry_hypotheses import SAMPLE_EVENTS
from .verdict import (
    BOOTSTRAP_DRAWS,
    BOOTSTRAP_SEED,
    CI_LEVEL,
    _quantile,
    event_of,
    net_of,
    pair_row,
    session_of,
)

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


def rule_reads(strategy: str, row: dict) -> dict[str, bool | None]:
    """Each of the arm's hypotheses on this entry, by name: True skips it, False keeps it, None could
    not be scored (a covariate is missing).

    `row` is a trade as the ledger stores it, or the control's save spec: `entry_context` may be a
    dict or its JSON, and both are read the same way the hypotheses read the stored row."""
    ctx = row.get("entry_context")
    stored = {**row, "entry_context": ctx if isinstance(ctx, str) or ctx is None else json.dumps(ctx)}
    return {name: _BY_NAME[name].skips(stored) for name in RULES[strategy]}


def skips(strategy: str, row: dict) -> list[str]:
    """The names of the arm's hypotheses that skip this entry; empty means enter. One that could not
    be scored does not skip: the live path, which refuses it, reads `rule_reads`."""
    return [name for name, read in rule_reads(strategy, row).items() if read is True]


def applies(strategy: str, session: str) -> bool:
    """Whether the arm runs for this strategy on this session (an ISO date)."""
    return strategy in RULES and str(session) >= START


def twin_spec(save_spec: dict, strategy: str) -> dict:
    """The twin of a saved control entry: identical but for its order id and arm."""
    return {**save_spec, "order_id": f"filtered-{save_spec['order_id']}", "arm": tag(strategy)}


# --------------------------------------------------------------------------- the paired read
def _rows(conn: sqlite3.Connection, arm: str) -> list[dict]:
    rows = [dict(r) for r in conn.execute("SELECT * FROM trades WHERE arm = ? ORDER BY opened_at", (arm,))]
    return [t for t in rows if (session_of(t.get("opened_at")) or "") >= START]


def _closed(rows: list[dict]) -> list[dict]:
    return [t for t in rows if t.get("status") == "closed"]


def _ror(rows: list[dict]) -> float | None:
    cap = sum(float(t.get("capital_at_risk") or 0.0) for t in rows)
    return round(sum(net_of(t) for t in rows) / cap * 100, 2) if cap > 0 else None


def _interval(diffs: dict, seed: int = BOOTSTRAP_SEED, draws: int = BOOTSTRAP_DRAWS) -> list[float] | None:
    """90% interval of the arm's net minus the control's, summed over events, resampling events."""
    keys = sorted(diffs, key=lambda k: (k[0], k[1] or ""))
    if len(keys) < 2:
        return None
    vals = [diffs[k] for k in keys]
    rng = random.Random(seed)
    sums = sorted(sum(vals[rng.randrange(len(vals))] for _ in vals) for _ in range(draws))
    tail = (1 - CI_LEVEL) / 2
    return [round(_quantile(sums, tail), 2), round(_quantile(sums, 1 - tail), 2)]


def read(conn: sqlite3.Connection, strategy: str) -> dict:
    """The paired read for one strategy (module docstring)."""
    control = _rows(conn, f"strat_test:{strategy}")
    arm = _rows(conn, tag(strategy))
    twins = {t["order_id"]: t for t in arm}
    control_ids = {t["order_id"] for t in control}

    classes: dict[str, list[dict]] = {"kept": [], "skipped": [], "undetermined": []}
    for t in control:
        twin = twins.get(f"filtered-{t['order_id']}")
        if twin is not None:
            classes["kept"].append(t)
        elif skips(strategy, t):
            classes["skipped"].append(t)
        else:
            classes["undetermined"].append(t)
    unpaired = [
        t["order_id"]
        for t in arm
        if not t["order_id"].startswith("filtered-") or t["order_id"][9:] not in control_ids
    ]

    # Per-event difference, arm net minus control net, over closed trades; an event is a control's.
    diffs: dict = {}
    drift = {"pairs": 0, "net": 0.0}
    pairs: list[dict] = []
    for t in _closed(classes["kept"]):
        twin = twins[f"filtered-{t['order_id']}"]
        if twin.get("status") != "closed":
            continue
        d = net_of(twin) - net_of(t)
        drift["pairs"] += 1
        drift["net"] += d
        pairs.append(pair_row(t, twin, False))
        diffs[event_of(t)] = diffs.get(event_of(t), 0.0) + d
    skipped_closed = _closed(classes["skipped"])
    for t in skipped_closed:
        diffs[event_of(t)] = diffs.get(event_of(t), 0.0) - net_of(t)
        pairs.append(pair_row(t, None, True))

    control_closed, arm_closed = _closed(control), _closed(arm)
    skip_effect = {
        "trades": len(skipped_closed),
        "control_net": round(sum(net_of(t) for t in skipped_closed), 2),
    }
    events = len({event_of(t) for t in control_closed})
    control_ror, arm_ror = _ror(control_closed), _ror(arm_closed)

    if events < SAMPLE_EVENTS:
        verdict = {"status": "pending", "events": events, "needed": SAMPLE_EVENTS}
    elif skip_effect["control_net"] >= 0:
        verdict = {"status": "fail", "events": events, "deciding": "skip_effect"}
    elif control_ror is None or arm_ror is None or arm_ror <= control_ror:
        verdict = {"status": "fail", "events": events, "deciding": "net_over_capital_at_risk"}
    else:
        verdict = {"status": "pass", "events": events, "deciding": "both"}

    return {
        "strategy": strategy,
        "start": START,
        "rule": list(RULES[strategy]),
        "classes": {k: len(v) for k, v in classes.items()},
        "undetermined": [t["order_id"] for t in classes["undetermined"]],
        "unpaired": unpaired,
        "skip_effect": skip_effect,
        "pair_drift": {"pairs": drift["pairs"], "net": round(drift["net"], 2)},
        "control": {
            "closed": len(control_closed),
            "net": round(sum(net_of(t) for t in control_closed), 2),
            "ror_pct": control_ror,
        },
        "arm": {
            "closed": len(arm_closed),
            "net": round(sum(net_of(t) for t in arm_closed), 2),
            "ror_pct": arm_ror,
        },
        "pairs": pairs,
        "open_pairs": len(classes["kept"]) + len(classes["skipped"]) - len(pairs),
        "difference_interval": _interval(diffs),
        "bootstrap": {"seed": BOOTSTRAP_SEED, "draws": BOOTSTRAP_DRAWS, "cluster": "symbol + open session"},
        "verdict": verdict,
    }


def main(argv=None) -> int:
    """`python -m cherrypick.earnings.filtered_arm_read [--strategy X] [--db PATH]`

    Opens the ledger read-only before anything else, so a missing path raises and creates nothing.
    """
    import argparse

    from cherrypick.earnings import paths as _paths

    ap = argparse.ArgumentParser(prog="filtered-arm", description="the filtered arm against its control")
    ap.add_argument("--strategy", choices=sorted(RULES))
    ap.add_argument("--db", help="paper ledger path")
    args = ap.parse_args(argv)

    path = args.db or str(_paths.data_path("paper_trades.db"))
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        out = [read(conn, s) for s in ([args.strategy] if args.strategy else sorted(RULES))]
    finally:
        conn.close()
    print(json.dumps({"ok": True, "results": out}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
