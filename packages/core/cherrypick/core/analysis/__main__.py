"""`python -m cherrypick.core.analysis` — the strategy-analysis CLI.

A JSON-in/JSON-out bridge over `ledgers.READERS` and `arm_reading`, for the console, which cannot
import Python -- the same pattern, arguments and grouping as `python -m cherrypick.core.metrics`,
so the two never disagree about which records make up an arm.

Command:
    read --db PATH --schema SCHEMA [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--era ERA]

    [--module NAME] [--allocations PATH] [--history-db PATH]

`--era` keeps only records stamped with that era, as in the metrics CLI. `--module` names whose
declared allocations (`capital.load_allocations`) apply; without it none do. `--history-db` is the
regime history the entries are joined to (`core.regime`), for every schema but flies' and MEIC's.

Output: {"ok": true, "schema": ..., "version": N, "n_records": N,
         "allocations": {"module", "path", "error"}, "regime": {"joined", "history_db", "reason"},
         "holds_shares": bool (`ledgers.holds_shares`),
         "thresholds": {"stress_sessions": int, "sharpe_sessions": int, "rolling_sessions": int},
         "groups": {tag: <arm_reading> + "window"}}
where `tag` is the arm and each group's `window` is `windows.arm_windows`' entry for it plus
`first_entry`, the earliest entry among the records read (`windows.first_entry`), and
`read_from` / `read_from_set_by`, the later of the two and which set it (`windows.read_from`).
An unknown schema or an unreadable db returns {"ok": false, "error": ...}, never a traceback.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cherrypick.core import ledgers, metrics, regime
from cherrypick.core.profiles import group_by_tag

from . import STRESS_MIN_SESSIONS, VERSION, arm_reading, buckets, capital, windows

#: Schemas whose module cuts its P&L by the recorded regime itself (core.regimecuts).
OWN_REGIME_CUTS = frozenset({"fly_book", "meic_ic"})


def cmd_read(args) -> dict:
    # The metrics CLI's own window (`ledgers.open_window`), era included, so a console slide scoped
    # by era reads the same rows through either bridge.
    era = getattr(args, "era", None)
    try:
        with ledgers.open_window(args.db, args.schema, args.start, args.end, era) as (conn, records):
            breaks, break_schema = windows.read_breaks(conn)
    except ledgers.WindowRefused as refused:
        return {"ok": False, "error": str(refused)}
    # Each arm's window (windows.py): its own era where the ledger's breaks name arms, else the
    # suite's. Evaluated as of the latest session read, so the same rows always give the same
    # windows. `--window suite` reads every arm over the suite window alone.
    mode = getattr(args, "window", None) or "arm"
    sessions = [r["session"] for r in records if r.get("session")]
    as_of = args.end or (max(sessions) if sessions else None)
    arms = sorted({r["arm"] for r in records})
    if mode == "arm":
        arm_window = windows.arm_windows(breaks, break_schema, arms, as_of, args.start)
    else:
        why = "every arm read over the suite window (--window suite)"
        arm_window = {
            a: {"scope": windows.SCOPE_SUITE, "start": args.start, "break": None, "reason": why} for a in arms
        }
    records = [
        r
        for r in records
        if arm_window[r["arm"]]["start"] is None or (r.get("session") or "") >= arm_window[r["arm"]]["start"]
    ]
    # The market each trade was entered into, for the regime breakdowns (buckets.py) -- except where
    # the module cuts its own regime nightly, which the analysis page shows instead.
    schema = ledgers.canonical_schema(args.schema)
    history_db = getattr(args, "history_db", None)
    if schema in OWN_REGIME_CUTS:
        regime_join = {"joined": 0, "history_db": None, "reason": "the module writes its own regime cuts"}
    else:
        joined = buckets.attach_regime(records, lambda ts: regime.markets_at(ts, history_db=history_db))
        path = str(history_db or regime.default_history_db())
        regime_join = {"joined": joined, "history_db": path, "reason": None}
    # Grouped as core.metrics' CLI groups them (see its `_records`): one group per arm, so the two
    # bridges always describe the same set of records.
    for r in records:
        r["group_tag"] = r["arm"]
    # The module's declared allocations, by arm. A malformed file applies nothing and says why at
    # the top level: the rest of the analysis does not depend on it, so it is not a refusal.
    module = getattr(args, "module", None)
    alloc_path = getattr(args, "allocations", None)
    allocations = {"module": module, "path": str(alloc_path or capital.allocation_path()), "error": None}
    declared: dict = {}
    if module:
        try:
            declared = capital.load_allocations(Path(alloc_path) if alloc_path else None).get(module, {})
        except capital.AllocationError as exc:
            allocations["error"] = str(exc)

    def summarize(group: list) -> dict:
        # Every record in a group shares its arm, and reads its arm's line and window. The window can
        # open long before the arm's first trade, so the first entry read rides beside it.
        arm = group[0]["arm"]
        first = windows.first_entry(group)
        window = {
            **arm_window[arm],
            "first_entry": first,
            **windows.read_from(arm_window[arm]["start"], first),
        }
        return {**arm_reading(group, declared.get(arm)), "window": window}

    groups = group_by_tag(records, tag_key="group_tag", summarize=summarize)
    n = len(records)
    return {
        "ok": True,
        "schema": args.schema,
        "version": VERSION,
        "n_records": n,
        "window": {"mode": mode, "as_of": as_of, "breaks": break_schema, "floor": args.start},
        "allocations": allocations,
        "regime": regime_join,
        "holds_shares": ledgers.holds_shares(args.schema),
        # The sessions a withheld figure waits for, so a page can say when it will show.
        "thresholds": {
            "stress_sessions": STRESS_MIN_SESSIONS,
            "sharpe_sessions": metrics.MIN_EFFECTIVE_N,
            "rolling_sessions": metrics.ROLLING_WINDOW,
        },
        "groups": groups,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cherrypick.core.analysis", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rd = sub.add_parser("read")
    rd.add_argument("--db", required=True)
    rd.add_argument(
        "--schema", required=True, choices=sorted(set(ledgers.READERS) | set(ledgers.SCHEMA_ALIASES))
    )
    rd.add_argument("--start", default=None)
    rd.add_argument("--end", default=None)
    rd.add_argument("--era", default=None, help="one stamped era (ERA_SCHEMAS only), or ALL")
    rd.add_argument("--module", default=None, help="whose declared allocations apply (arm_capital.json)")
    rd.add_argument("--allocations", default=None, help="the allocation file, if not the default")
    rd.add_argument("--history-db", default=None, help="the gex recorder's history db, if not the default")
    rd.add_argument(
        "--window",
        choices=("arm", "suite"),
        default="arm",
        help="each arm's own era where the breaks name arms (default), or the suite window for every arm",
    )
    args = ap.parse_args(argv)
    result = cmd_read(args)
    print(json.dumps(result))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
