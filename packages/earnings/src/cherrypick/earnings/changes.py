"""Every change earnings has under test, in one read: the filtered arms and the exit arms, each against its
own control, in one shape. The console's changes tab draws it.

The pairs, the interval and the verdict are `filtered_arm.read`'s and `exit_arm.read`'s own; this module
adds up their pairs and picks nothing. A difference is the arm's net less its control's over the closed
pairs, an entry a filter left out counting at $0. An open pair and an entry with no twin are counted and
left out of the difference.

- `tests.effect`: the pairs the rule changed add up to more than $0.
- `tests.return`: the arm's net over capital at risk beats the control's. None when either has no reading.
  A filter's is over every closed trade on each side, so an entry with no twin counts there.

Both are what the verdict asks once `needed` events have closed; before that they are readings so far.

The read opens the ledger read-only and writes nothing.

`python -m cherrypick.earnings.changes [--db PATH]` prints it as JSON.
"""

from __future__ import annotations

import sqlite3

from . import exit_arm, filtered_arm
from .entry_hypotheses import SAMPLE_EVENTS


def _side(pairs: list[dict]) -> dict:
    return {"pairs": len(pairs), "difference": round(sum(p["difference"] for p in pairs), 2)}


def _change(
    kind: str, rule: str, r: dict, arm: str, control_ror: float | None, arm_ror: float | None, no_copy
) -> dict:
    changed = _side([p for p in r["pairs"] if p["changed"]])
    same = _side([p for p in r["pairs"] if not p["changed"]])
    both = None not in (control_ror, arm_ror)
    return {
        "arm": arm,
        "kind": kind,
        "rule": rule,
        "strategy": r["strategy"],
        "start": r["start"],
        "changed": changed,
        "same": same,
        "difference": round(changed["difference"] + same["difference"], 2) if r["pairs"] else None,
        "interval": r["difference_interval"],
        "no_copy": len(no_copy),
        "open_pairs": r["open_pairs"],
        "ror_pct": {"control": control_ror, "arm": arm_ror},
        "tests": {
            "effect": changed["difference"] > 0 if changed["pairs"] else None,
            "return": arm_ror > control_ror if both else None,
        },
        "events": r["verdict"]["events"],
        "status": r["verdict"]["status"],
        "pairs": sorted(r["pairs"], key=lambda p: (p["session"] or "", p["symbol"] or ""), reverse=True),
    }


def build(conn: sqlite3.Connection) -> dict:
    """Every arm under test (module docstring)."""
    out = []
    for s in sorted(filtered_arm.RULES):
        r = filtered_arm.read(conn, s)
        out.append(
            _change(
                "filter",
                "filter",
                r,
                filtered_arm.tag(s),
                r["control"]["ror_pct"],
                r["arm"]["ror_pct"],
                r["undetermined"],
            )
        )
    for s in exit_arm.STRATEGIES:
        r = exit_arm.read(conn, s)
        out.append(
            _change(
                "exit",
                exit_arm.exit_for(s),
                r,
                r["arm"],
                r["control"]["ror_pct_on_pairs"],
                r["arm_on_pairs"]["ror_pct"],
                r["undetermined"],
            )
        )
    return {"needed": SAMPLE_EVENTS, "changes": out}


def main(argv=None) -> int:
    """Opens the ledger read-only before anything else, so a missing path raises and creates nothing."""
    import argparse
    import json

    from . import paths as _paths

    ap = argparse.ArgumentParser(
        prog="changes", description="every earnings arm under test against its control"
    )
    ap.add_argument("--db", help="paper ledger path")
    args = ap.parse_args(argv)
    path = args.db or str(_paths.data_path("paper_trades.db"))
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        out = build(conn)
    finally:
        conn.close()
    print(json.dumps({"ok": True, **out}, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
