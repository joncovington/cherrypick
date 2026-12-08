"""`python -m cherrypick.core.metrics` — the shared calibration-reading CLI.

A JSON-in/JSON-out bridge over `ledgers.READERS` + `profiles.group_by_tag` +
`calibration_reading`, for a read-only TypeScript surface (the console) that cannot import Python
directly -- same pattern as `cherrypick.core.auth` and `cherrypick.core.calendar`'s own
`__main__.py`. No new metric logic: this is the same normalise-then-summarize path
`orchestrator.report`/`calibrate` already run, pointed at one schema's ledger and grouped by its
own profile tag.

Command:
    read --db PATH --schema {meic_ic|earnings|fly_book|dc_week|pmcc|curve_vx|bwb_132}
         [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--era ERA]

`--era` keeps only records stamped with that era (a schema in `ledgers.ERA_SCHEMAS`; any other
schema is refused rather than silently unfiltered). An unstamped row never matches. `ALL`, or no
flag, applies no era filter.

Output: {"ok": true, "schema": ..., "n_records": N,
         "groups": {tag: {"reading": <calibration_reading>,
                           "session_nets": [[session, net], ...],
                           "first_unscored": {"session": first session holding a record with
                                              no net, or null, "records": how many},
                           "trade_nets": [net, ...],
                           "rolling", "tail", "underwater" (`core.analysis.underwater`),
                           "money": {trades, unrecorded, gross, fees, settlement, slippage, net,
                                     slippage_inside_fill}}}}
where `tag` is the record's arm.

    trades --db PATH --schema SCHEMA [--start --end --era] [--tag TAG]

The same records, one row each (`TRADE_KEYS` plus `tag`), sorted by session and entry time:
{"ok": true, "schema": ..., "era": ..., "trades": [...]}. A session's rows under one tag sum to
that tag's `session_nets` entry for the session, because both come from one read (`_records`).
An unknown schema or an unreadable db returns {"ok": false, "error": ...} rather than a traceback
crossing the subprocess boundary -- the console renders `error` on the card head, per its own
"never silent" data rule.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import date, timedelta

from cherrypick.core import clock, ledgers
from cherrypick.core.db import connect_ro
from cherrypick.core.excursions import armmarked
from cherrypick.core.profiles import group_by_tag

from . import (
    calibration_reading,
    cvar_tail,
    first_unscored,
    mae_quartiles,
    money,
    net_by_label,
    rolling_eras,
    session_nets_dated,
    with_trials,
)


def _records(args) -> tuple[list[dict] | None, dict | None]:
    """`(records, None)`, each carrying its `group_tag`, or `(None, refusal)`. The one read both
    commands share, so a `trades` listing is exactly the records behind a `read` group's nets."""
    records, why = ledgers.read_window(args.db, args.schema, args.start, args.end, getattr(args, "era", None))
    if records is None:
        return None, {"ok": False, "error": why}
    # One group per arm. Each past advisor book is its own arm, one experiment each, so the arm
    # alone keeps them apart (an `experiment_id` column some ledgers keep is inert history). A live
    # MEIC close reads under the arm that took it, not the account (`open_window`).
    for r in records:
        r["group_tag"] = r["arm"]
    return records, None


def _marked(db: str, schema: str, groups: dict[str, list]) -> dict[str, dict]:
    """Each arm marked whole (`excursions.armmarked`), where `schema` marks its arms; one read-only
    connection and one read of what the arms share."""
    if schema not in armmarked.ARM_MARKED:
        return {}
    try:
        conn = connect_ro(db, row_factory=None)
    except sqlite3.Error:
        return {}
    cache: dict = {}
    try:
        return {
            arm: m
            for arm, rows in groups.items()
            if (m := armmarked.arm_marked(conn, schema, arm, rows, cache))
        }
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def _held(db: str, schema: str, read_arms: set[str]) -> dict[str, dict]:
    """Each arm holding a position now that closed nothing in the read, marked at its holdings alone,
    where `schema` marks its arms. Its `closed` is the read window's, which is zero by construction:
    an arm that closed positions before `--start` and holds one now is here with closed 0, not its
    lifetime figure. Kept apart from the groups, which are the closed
    records' readings: an arm here has no reading to give. It reads the live book, whatever `--start`
    bounded the groups to, so `cmd_read` emits it only for a read with no end date and no era scope."""
    if schema not in armmarked.ARM_MARKED:
        return {}
    try:
        conn = connect_ro(db, row_factory=None)
    except sqlite3.Error:
        return {}
    cache: dict = {}
    try:
        return {
            arm: m
            for arm in armmarked.held_arms(conn, schema)
            if arm not in read_arms and (m := armmarked.arm_marked(conn, schema, arm, [], cache))
        }
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def _breaks(db: str) -> tuple[list[dict], str]:
    """The ledger's measurement breaks and their schema (`analysis.windows.read_breaks`)."""
    from cherrypick.core.analysis import windows

    try:
        conn = ledgers.connect_ro(db)
        try:
            return windows.read_breaks(conn)
        finally:
            conn.close()
    except sqlite3.OperationalError:
        return [], "none"


def _regime_labels(through: str | None) -> dict:
    """Each session's market trend (`core.marketregime`, SPX daily bars before the session, no
    look-ahead) for the performance tab's ribbon (#996), or why there are none. Best effort: a
    missing or unreadable stream cache leaves the reading whole and says so."""
    from cherrypick.core import db as _db
    from cherrypick.core import marketregime, streamcache

    try:
        conn = _db.connect_ro(streamcache.cache_path())
        try:
            doc = marketregime.build(conn, "SPX", through=through)
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001 -- a description of the market, never a reason to fail the read
        return {"ok": False, "error": f"market regime unavailable: {exc}", "labels": {}}
    labels = {r["session"]: r.get("trend") for r in doc.get("series") or [] if r.get("status") == "measured"}
    return {"ok": True, "symbol": "SPX", "axis": "trend", "source": "core.marketregime", "labels": labels}


def cmd_read(args) -> dict:
    records, refusal = _records(args)
    if refusal is not None:
        return refusal
    era = getattr(args, "era", None)
    from cherrypick.core.analysis import modeled_counts, session_calendar, underwater, windows

    breaks, break_schema = _breaks(args.db)
    ran = ledgers.sessions_run(args.db, args.schema)
    held_sessions = ledgers.held_by_session(args.db, args.schema, clock.today_iso())
    read_at = time.time()  # a session still running is not one cut short
    by_arm: dict[str, list] = {}
    for r in records:
        by_arm.setdefault(r["arm"], []).append(r)
    marked = _marked(args.db, args.schema, by_arm)
    # Which strip the arm's page leads with: marked where the arm is marked whole, by session where the
    # schema holds nothing past the close, none where it holds positions it does not yet mark whole.
    overnight = ledgers.holds_overnight(args.schema)
    as_of = max((r.get("session") or "" for r in records), default=None) or None
    next_day = (date.fromisoformat(as_of) + timedelta(days=1)).isoformat() if as_of else None
    # The market's trend per session costs a stream-cache read, and only the performance tab draws it.
    regime = None
    if getattr(args, "regime", False):
        if records:
            regime = _regime_labels(next_day)
        else:
            regime = {"ok": False, "error": "no sessions to label", "labels": {}}

    def summarize(group: list) -> dict:
        dated = session_nets_dated(group)
        arm = group[0]["arm"]
        starts = windows.era_starts(breaks, break_schema, arm, as_of, getattr(args, "start", None))
        return {
            "reading": calibration_reading(group),
            "session_nets": [list(pair) for pair in dated],
            # The earliest session holding a record with no net, and how many: a running total over
            # `session_nets` has no net from there on, so a cumulative chart stops before it (#1848).
            "first_unscored": first_unscored(group),
            # #996 part 3: the rolling window restarting at each era, the CVaR's own tail, and net
            # by the market's trend, each computed here so the page only draws them.
            "rolling": rolling_eras(dated, starts),
            "tail": cvar_tail([v for _, v in dated]),
            # The fall from the highest net so far, per session, for the chart under the cumulative one.
            "underwater": underwater(dated),
            # Each weekday from the arm's first entry: its net, 0 where the loop ran and closed nothing,
            # partial where it was down for part of the session; `loop_log` false where the module
            # keeps no log of its runs, so a day with no close is unknown rather than quiet.
            "calendar": session_calendar(
                dated, windows.first_entry(group), ran, now=read_at, held=held_sessions.get(arm)
            ),
            "loop_log": ran is not None,
            # Closes modeled rather than measured, by kind (`analysis.modeled_counts`); only where one is.
            **({"modeled": m} if (m := modeled_counts(group)) else {}),
            # Closed net, open at its mark, the two together and the deepest fall below their high,
            # where the schema marks its arms whole (`core.excursions.armmarked`).
            **({"marked": marked[arm], "strip": "marked"} if arm in marked else {}),
            **({"strip": "by_session"} if not overnight else {}),
            **({"by_regime": net_by_label(dated, regime["labels"])} if regime is not None else {}),
            # An unrecorded net (n/r) is no trade's result; the reading's `unscored` counts it.
            "trade_nets": [round(r["net_pnl"], 2) for r in group if r.get("net_pnl") is not None],
            # The group's money laid out to add up: the costs tab's rows (`money`).
            "money": money(group),
        }

    groups = group_by_tag(records, tag_key="group_tag", summarize=summarize)
    # Each reading with the arms it was read among and its deflated Sharpe (#996).
    readings = with_trials(
        {tag: g["reading"] for tag, g in groups.items()},
        {tag: [tuple(p) for p in g["session_nets"]] for tag, g in groups.items()},
    )
    groups = {tag: {**g, "reading": readings[tag]} for tag, g in groups.items()}
    return {
        "ok": True,
        "schema": args.schema,
        "era": era,
        "n_records": len(records),
        "groups": groups,
        # Every group together, so a costs tab totals nothing itself.
        "money": money(records),
        # Arms holding positions that closed nothing in the read: their marked strip alone (#1737). The
        # live book, so only for a read with no end date and no era scope (`_held`).
        **(
            {"held": held}
            if args.end is None
            and getattr(args, "era", None) in (None, "", "ALL")
            and (held := _held(args.db, args.schema, set(groups)))
            else {}
        ),
        # Each session's market trend, for the ribbon (#996); its labels are what `by_regime` split by.
        **({"regime": regime} if regime is not None else {}),
    }


#: What a `trades` row carries: the record's own fields, renamed nowhere.
TRADE_KEYS = (
    "position_id",
    "symbol",
    "strategy",
    "session",
    "entry_time",
    "exit_time",
    "entry_spot",
    "exit_spot",
    "gross_pnl",
    "fees",
    "settlement",
    "slippage",
    "slippage_basis",
    "net_pnl",
)


def cmd_trades(args) -> dict:
    """The records behind `read`'s groups, one row each, optionally one tag's -- for a drill from a
    session's net to the trades that made it. Values are passed through unrounded and unrenamed;
    a field the schema does not record is None (n/r), never zero."""
    records, refusal = _records(args)
    if refusal is not None:
        return refusal
    tag = getattr(args, "tag", None)
    rows = [
        {"tag": r["group_tag"], **{k: r.get(k) for k in TRADE_KEYS}}
        for r in records
        if tag is None or r["group_tag"] == tag
    ]
    rows.sort(key=lambda t: (str(t["session"] or ""), str(t["entry_time"] or ""), t["tag"]))
    return {"ok": True, "schema": args.schema, "era": getattr(args, "era", None), "trades": rows}


def cmd_mae_net(args) -> dict:
    """Each position's MAE (from `core.excursions list`, on stdin as {positions: [{id, tag,
    mae}]}) beside its net from this ledger, joined on the position id (#996). A position with no
    trade of that id is counted in `unmatched`, never dropped quietly or given a net. Quartiles
    overall and per tag (`mae_quartiles`), and whether the schema's arms hold the same lots
    (`ledgers.arms_share_lots`), where only the per-tag quartiles mean anything."""
    records, refusal = _records(args)
    if refusal is not None:
        return refusal
    try:
        doc = json.loads(sys.stdin.read() or "{}")
    except ValueError as exc:
        return {"ok": False, "error": f"positions are not JSON: {exc}"}
    nets: dict[str, float] = defaultdict(float)
    for r in records:
        pid, net = r.get("position_id"), r.get("net_pnl")
        if pid is not None and net is not None:
            nets[str(pid)] += net
    pairs, unmatched, paired = [], 0, set()
    for p in doc.get("positions") or []:
        pid, mae = str(p.get("id") or ""), p.get("mae")
        # A position's net is paired once: a repeated id would count one trade twice.
        if pid in nets and pid not in paired and isinstance(mae, (int, float)):
            paired.add(pid)
            pairs.append({"id": pid, "tag": p.get("tag") or "", "mae": mae, "net": round(nets[pid], 2)})
        else:
            unmatched += 1
    per_tag: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for p in pairs:
        per_tag[p["tag"]].append((p["mae"], p["net"]))
    return {
        "ok": True,
        "pairs": pairs,
        "unmatched": unmatched,
        "quartiles": mae_quartiles([pair for side in per_tag.values() for pair in side]),
        "by_tag": {t: mae_quartiles(per_tag[t]) for t in sorted(per_tag)},
        "arms_share_lots": ledgers.arms_share_lots(args.schema),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cherrypick.core.metrics", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("read", "trades", "mae-net"):
        p = sub.add_parser(name)
        p.add_argument("--db", required=True)
        p.add_argument(
            "--schema", required=True, choices=sorted(set(ledgers.READERS) | set(ledgers.SCHEMA_ALIASES))
        )
        p.add_argument("--start", default=None)
        p.add_argument("--end", default=None)
        p.add_argument("--era", default=None, help="one stamped era (ERA_SCHEMAS only), or ALL")
        if name == "read":
            p.add_argument("--regime", action="store_true", help="each session's market trend, and net by it")
        if name == "trades":
            p.add_argument("--tag", default=None, help="one arm's trades")
    args = ap.parse_args(argv)
    fn = {"read": cmd_read, "trades": cmd_trades, "mae-net": cmd_mae_net}[args.cmd]
    result = fn(args)
    print(json.dumps(result))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
