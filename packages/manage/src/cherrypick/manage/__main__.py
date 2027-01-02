"""CLI for the daily position-management evaluation.

    python -m cherrypick.manage evaluate --snapshot PATH [--rules PATH]
    python -m cherrypick.manage remark --overlay PATH [--rules PATH]
    python -m cherrypick.manage reevaluate [--session YYYY-MM-DD] [--rules PATH]
    python -m cherrypick.manage rules [--rules PATH]
    python -m cherrypick.manage check-roll --trade ID --close LEG ... --open LEG ...
    python -m cherrypick.manage exit-plans --lists PATH [--rules PATH]
    python -m cherrypick.manage trades [--session YYYY-MM-DD] [--year YYYY] [--apply]
    python -m cherrypick.manage entry-plans [--session YYYY-MM-DD] [--backfill [--apply]] [--rules PATH]
    python -m cherrypick.manage audit [--session YYYY-MM-DD] [--year YYYY]

`evaluate` reads a broker snapshot (written by the orchestrator's `manage` verb, the only caller that
touches the broker), stores it, and writes the evaluation beside it. `remark` moves the session's stored
snapshot to an overlay of newer quotes (the orchestrator's `manage-marks`, once a minute: `remark.py`),
evaluates that, and stores the overlay, never the snapshot. `reevaluate` re-runs a stored snapshot --
the latest by default -- under the current rules, moved to its stored overlay when one stands, so a
changed threshold can be judged on yesterday's positions. `trades` reads a stored snapshot's history as
trade records (traderecord.py) and totals them by origin and shape with their return on risk; with
`--apply` it starts or adds to the write-once store, which every later full evaluation then adds to.
A full `evaluate` also records the exit plan of each new order placed by hand, once (entryplan.py), and
what was done with each closing order on a hand trade: placed, moved, and how it ended (exitorders.py).
`entry-plans` counts those plans; `--backfill` shows one for each hand trade that was open before the record
began, and `--apply` saves them. `audit` holds each saved plan against what was done: its stop, its last day,
its size and its rolls (audit.py). It writes nothing.
`exit-plans` reads one day's income lists and writes the exit plan of every trade in them (exitplan.py),
judged as if opened that day; it needs no snapshot. `rules` prints the effective ruleset and
anything in the override file that could not be applied. Every command prints one JSON object.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cherrypick.core import clock as _clock
from cherrypick.core.jsonio import write_json_atomic

from cherrypick.manage import audit as _audit
from cherrypick.manage import entrydelta as _entrydelta
from cherrypick.manage import entryplan as _entryplan
from cherrypick.manage import evaluate as _evaluate
from cherrypick.manage import exitorders as _exitorders
from cherrypick.manage import exitplan as _exitplan
from cherrypick.manage import exitticket as _exitticket
from cherrypick.manage import paths as _paths
from cherrypick.manage import pnlsource as _pnlsource
from cherrypick.manage import remark as _remark
from cherrypick.manage import rules as _rules
from cherrypick.manage import stream_request as _stream_request
from cherrypick.manage import tradeids as _tradeids
from cherrypick.manage import traderecord as _traderecord


def _run(snapshot: dict, rules_path: str | None, *, store: bool = True) -> dict:
    """Evaluate `snapshot` and write the evaluation. `store` keeps the snapshot itself too, as a new
    full snapshot, which retires the session's overlay (it was read against the one it replaces)."""
    rules, warnings, source = _rules.load(Path(rules_path) if rules_path else None)
    result = _evaluate.evaluate(snapshot, rules, warnings)
    _add_exit_tickets(snapshot, result, rules)
    result["rules_source"] = source
    result["remark"] = snapshot.get("remark")
    session = result["session"]
    entry_plans = _add_entry_plans(snapshot, result, rules, source) if store else None
    exit_orders = _add_exit_orders(snapshot, result) if store else None
    if store:
        write_json_atomic(_paths.snapshot_path(session), snapshot)
        _paths.marks_path(session).unlink(missing_ok=True)
        # Only a full snapshot adds to the trade IDs: a re-mark or a re-run reads the ones it carries.
        if result.get("ok") and "trade_ids" in snapshot:
            trades = [t for a in result["accounts"] for t in a["trades"]]
            _tradeids.record(_paths.trade_ids_path(), snapshot["trade_ids"], trades, session)
    trade_records = _add_trade_records(snapshot) if store else None
    target = _paths.eval_path(session)
    write_json_atomic(target, result)
    # The held legs, declared to the streamer so the console can mark them live until the next run.
    # Only from the newest evaluation: re-running a past session must not bring its positions back.
    newest = max((p.stem[5:] for p in target.parent.glob("eval-*.json")), default=session)
    if session >= newest:
        _stream_request.register(result)
    counts: dict[str, int] = {}
    for account in result["accounts"]:
        for action, n in account["counts"].items():
            counts[action] = counts.get(action, 0) + n
    return {
        "ok": result["ok"],
        "session": session,
        "written": str(target),
        "counts": counts,
        "rule_warnings": warnings,
        "error": result.get("error"),
        "trade_records": trade_records,
        "entry_plans": entry_plans,
        "exit_orders": exit_orders,
    }


def _add_exit_tickets(snapshot: dict, result: dict, rules: dict) -> None:
    """The closing order each trade would get (exitticket.py). A failure leaves the trades without one and
    is stated on the evaluation, never the end of it."""
    result["exit_tickets_error"] = None
    try:
        _exitticket.attach(snapshot, result, rules)
    except Exception as exc:  # noqa: BLE001 -- a missing ticket, never a missing evaluation
        result["exit_tickets_error"] = f"{type(exc).__name__}: {exc}"[:300]
        for trade in (t for a in result["accounts"] for t in a["trades"]):
            trade["exit_tickets"] = []


def _add_entry_plans(snapshot: dict, result: dict, rules: dict, source: str | None) -> dict | None:
    """Record the exit plan of each hand order this snapshot is the first to see, and name on it the
    ones it recorded, so the same snapshot read again records none. A failure is reported, never the
    evaluation's."""
    if "entry_plans" in snapshot or not result.get("ok"):
        return None
    try:
        out = _entryplan.record(snapshot, result, rules, _paths.entry_plans_path(), source)
    except Exception as exc:  # noqa: BLE001 -- a missing record, never a missing evaluation
        out = {"error": f"{type(exc).__name__}: {exc}"[:300]}
    if out is None:
        return None
    snapshot["entry_plans"] = out.get("added") or []
    return {**out, "added": len(snapshot["entry_plans"])}


def _add_exit_orders(snapshot: dict, result: dict) -> dict | None:
    """Record what the account's order history shows of each closing order on a hand trade. A failure is
    reported, never the evaluation's."""
    if not result.get("ok"):
        return None
    try:
        return _exitorders.record(snapshot, result, _paths.exit_orders_path())
    except Exception as exc:  # noqa: BLE001 -- a missing record, never a missing evaluation
        return {"error": f"{type(exc).__name__}: {exc}"[:300]}


def _add_trade_records(snapshot: dict) -> dict | None:
    """Add the snapshot's trades to the record store, once `trades --apply` has started it. A failure
    is reported, never the evaluation's."""
    path = _paths.trade_records_path()
    if not path.exists() or "live_ledger_positions" not in snapshot:
        return None
    try:
        store = json.loads(path.read_text(encoding="utf-8"))
        counts = _traderecord.record(store, _traderecord.from_snapshot(snapshot))
        write_json_atomic(path, store)
        return counts
    except Exception as exc:  # noqa: BLE001 -- a missing record, never a missing evaluation
        return {"error": f"{type(exc).__name__}: {exc}"[:300]}


def _snapshot_file(session: str | None) -> Path | None:
    """A session's stored snapshot, the newest by default; None when there is none."""
    found = sorted(_paths.data_dir().glob("snapshot-*.json"))
    path = _paths.snapshot_path(session) if session else found[-1] if found else None
    return path if path and path.exists() else None


def cmd_entry_plans(args) -> dict:
    """How many exit plans are saved, by when they were made; `--backfill` adds the hand trades of the
    stored snapshot that were open before the record began, shown only unless `--apply`."""
    if args.apply and not args.backfill:
        return {"ok": False, "error": "--apply goes with --backfill"}
    target = _paths.entry_plans_path()
    out: dict = {"ok": True}
    if args.backfill:
        path, newest = _snapshot_file(args.session), _snapshot_file(None)
        if path is None:
            return {"ok": False, "error": "no stored snapshot; run `run.py manage` first"}
        if args.apply and path != newest:
            return {
                "ok": False,
                "error": "--apply reads the newest snapshot only: one open in an older may have closed",
            }
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        rules, warnings, source = _rules.load(Path(args.rules) if args.rules else None)
        result = _evaluate.evaluate(snapshot, rules, warnings)
        if not result.get("ok"):
            return {"ok": False, "error": result.get("error") or "the snapshot could not be evaluated"}
        done = _entryplan.backfill(
            snapshot, result, rules, target, source, made_on=_clock.today_iso(), apply=args.apply
        )
        if done is None:
            return {"ok": False, "error": "entry_plan.enabled is off"}
        out |= {
            "ok": not done["errors"],
            "session": snapshot["session"],
            "applied": bool(args.apply and done["added"]),
            "waiting": done["waiting"],
            "errors": done["errors"],
            "rule_warnings": warnings,
            "backfill": [
                {
                    "account": f"****{str(r['order']['account'])[-4:]}",
                    **{k: r["order"][k] for k in ("underlying", "opened", "legs", "cash")},
                    **{k: r["plan"][k] for k in ("shape", *_entryplan.LINES, "missing")},
                    **{k: r["risk"][k] for k in ("risk", "risk_reason")},
                }
                for r in done["records"]
            ],
        }
    counts = _entryplan.timings(target)
    if counts is None:
        return {**out, "ok": False, "error": f"{target.name} cannot be read"}
    return {**out, "timing": counts}


def cmd_audit(args) -> dict:
    """Each saved exit plan against the stored snapshot's history and evaluations; writes nothing."""
    path = _snapshot_file(args.session)
    if path is None:
        return {"ok": False, "error": "no stored snapshot; run `run.py manage` first"}
    target = _paths.entry_plans_path()
    store = _entryplan.load(target)
    if store is None:
        return {"ok": False, "error": f"{target.name} cannot be read"}
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    trade_ids, _ = _tradeids.load(_paths.trade_ids_path())
    first, unreadable = _audit.first_session(store), []
    evaluations = {}
    for found in _paths.data_dir().glob("eval-*.json"):
        session = found.stem[5:]
        if first is None or not first <= session <= str(snapshot["session"]):
            continue
        try:
            evaluations[session] = json.loads(found.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            unreadable.append(session)
    built = _traderecord.from_snapshot(snapshot, own_legs=True)
    out = _audit.audit(store, snapshot, built, trade_ids, evaluations, year=args.year)
    return {"ok": True, **out, "evaluations_unreadable": sorted(unreadable)}


def cmd_trades(args) -> dict:
    """The stored snapshot's history as trade records, totalled; `--apply` adds them to the store."""
    path = _snapshot_file(args.session)
    if path is None:
        return {"ok": False, "error": "no stored snapshot; run `run.py manage` first"}
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    built = _traderecord.from_snapshot(snapshot)
    out = {"ok": True, "session": snapshot.get("session"), **_traderecord.report(built, year=args.year)}
    if not built["ledger_copy"]:
        out["warning"] = "this snapshot has no live-ledger copy (v22): every trade reads as hand"
    if args.apply:
        if not built["ledger_copy"]:
            return {
                "ok": False,
                "error": "this snapshot predates the live-ledger copy; run `run.py manage` first",
            }
        target = _paths.trade_records_path()
        store = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
        out["applied"] = _traderecord.record(store, built)
        write_json_atomic(target, store)
    return out


def earnings_trades_seen(session: str, folder: Path | None = None) -> dict:
    """The earnings trades the newest stored evaluation BEFORE `session` found, keyed as
    `evaluate.earnings_trade` keys them (underlying and short expiry), with their report. Carried
    into the snapshot so a trade is still known as one the day after its report, when the broker may
    already show next quarter's date; a trade whose short has expired is dropped. Stored in the
    snapshot, so `reevaluate` reads the same record and gives the same answer twice. An evaluation
    with no trades (a day the broker could not be read) or one that cannot be read is passed over, so
    one failed day does not make every earnings trade forget its report."""
    folder = _paths.data_dir() if folder is None else folder
    earlier = sorted((p for p in folder.glob("eval-*.json") if p.stem[5:] < session), reverse=True)
    doc: dict = {}
    for path in earlier:
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if any(account.get("trades") for account in found.get("accounts") or []):
            doc = found
            break
    seen = {}
    for account in doc.get("accounts") or []:
        for t in account.get("trades") or []:
            et = t.get("earnings_trade")
            if et and et.get("key") and et["key"].split("|", 1)[1] >= session:
                seen[et["key"]] = {
                    "report": et.get("report"),
                    "time": et.get("time_of_day"),
                    "opened": et.get("opened"),
                }
    return seen


def cmd_evaluate(args) -> dict:
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    if "earnings_trades_seen" not in snapshot and snapshot.get("session"):
        snapshot["earnings_trades_seen"] = earnings_trades_seen(snapshot["session"])
    # Only a full snapshot records a delta at entry: it is the one whose underlying price is read
    # after the fill. A remark or a re-run reads the records the stored snapshot already carries.
    if "entry_deltas" not in snapshot and snapshot.get("session"):
        rules, _, _ = _rules.load(Path(args.rules) if args.rules else None)
        snapshot["entry_deltas"] = _entrydelta.record(snapshot, rules, _paths.entry_deltas_path())
    # The trade IDs as they stand, carried so a re-run of this snapshot assigns the same ones.
    if "trade_ids" not in snapshot:
        snapshot["trade_ids"], _ = _tradeids.load(_paths.trade_ids_path())
    # The exit plans saved at entry, carried so a re-run of this snapshot draws up the same tickets.
    if "entry_plan_lines" not in snapshot:
        snapshot["entry_plan_lines"] = _entryplan.carried(_paths.entry_plans_path())
    # Each account's net liq and marks when the week and the months began, for the P&L by source.
    if "pnl_anchors" not in snapshot and snapshot.get("session"):
        snapshot["pnl_anchors"] = _pnlsource.anchors(
            snapshot["session"],
            _paths.data_dir(),
            {_pnlsource.account_key(a) for a in (snapshot.get("positions") or {}).get("accounts") or []},
        )
    return _run(snapshot, args.rules)


def _stored(session: str | None) -> dict | None:
    """A session's stored snapshot (the latest by default), moved to its stored overlay when one was
    read against it; None when there is no snapshot."""
    if session:
        path = _paths.snapshot_path(session)
    else:
        found = sorted(_paths.data_dir().glob("snapshot-*.json"))
        if not found:
            return None
        path = found[-1]
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    marks = _paths.marks_path(snapshot["session"])
    if marks.exists():
        overlay = json.loads(marks.read_text(encoding="utf-8"))
        if overlay.get("base_generated_at") == snapshot.get("generated_at"):
            return _remark.apply(snapshot, overlay)
    return snapshot


def cmd_remark(args) -> dict:
    """The session's stored snapshot moved to the overlay's quotes, evaluated; the overlay is stored
    beside the evaluation, the snapshot is left as it is."""
    overlay = json.loads(Path(args.overlay).read_text(encoding="utf-8"))
    base = _paths.snapshot_path(str(overlay.get("session")))
    if not base.exists():
        return {"ok": False, "error": f"no stored snapshot for {overlay.get('session')}"}
    snapshot = json.loads(base.read_text(encoding="utf-8"))
    try:
        moved = _remark.apply(snapshot, overlay)
    except _remark.StaleOverlay as exc:
        return {"ok": False, "stale": True, "error": str(exc)}
    out = _run(moved, args.rules, store=False)
    write_json_atomic(_paths.marks_path(snapshot["session"]), overlay)
    return {**out, "remark": moved["remark"]}


def cmd_reevaluate(args) -> dict:
    snapshot = _stored(args.session)
    if snapshot is None:
        return {"ok": False, "error": "no stored snapshot"}
    return _run(snapshot, args.rules, store=False)


def cmd_rules(args) -> dict:
    rules, warnings, source = _rules.load(Path(args.rules) if args.rules else None)
    return {"ok": not warnings, "source": source, "warnings": warnings, "rules": rules}


def cmd_exit_plans(args) -> dict:
    """One plan per trade in the lists file, in manage's own home. `lists_built_at` is the build it was
    made from: a reader shows no plan beside a list built since."""
    doc = json.loads(Path(args.lists).read_text(encoding="utf-8"))
    rules, warnings, source = _rules.load(Path(args.rules) if args.rules else None)
    plans = _exitplan.for_lists(doc, rules)
    target = _paths.exit_plans_path(doc["session"])
    write_json_atomic(
        target,
        {
            "session": doc["session"],
            "lists_built_at": doc.get("built_at"),
            "rules_source": source,
            "plans": plans,
        },
        indent=None,
    )
    return {
        "ok": True,
        "session": doc["session"],
        "written": str(target),
        "plans": sum(p is not None for p in plans.values()),
        "unpriced": sum(p is None for p in plans.values()),
        "rule_warnings": warnings,
    }


def cmd_check_roll(args) -> dict:
    """Judge a proposed roll of one trade against the stored snapshot (latest by default)."""
    from datetime import date

    from cherrypick.manage import rollcheck as _rollcheck

    snapshot = _stored(args.session)
    if snapshot is None:
        return {"ok": False, "error": "no stored snapshot; run `run.py manage` first"}
    rules, _warnings, _source = _rules.load(Path(args.rules) if args.rules else None)
    result = _evaluate.evaluate(snapshot, rules)
    wanted = args.trade.upper()
    # A trade by its stable ID; a bare name stands for its one trade when it has only one.
    on_name = [
        t for a in result["accounts"] for t in a["trades"] if str(t.get("underlying", "")).upper() == wanted
    ]
    if len(on_name) == 1:
        wanted = str(on_name[0].get("trade_id", "")).upper()
    for account in result["accounts"]:
        for trade in account["trades"]:
            if str(trade.get("trade_id", "")).upper() == wanted:
                metrics = (snapshot.get("metrics") or {}).get(trade["underlying"]) or {}
                # Shares held on the name cover its calls, whichever trade the shares were grouped in.
                shares = sum(
                    leg["quantity"]
                    for t in account["trades"]
                    if t["underlying"] == trade["underlying"]
                    for leg in t["legs"]
                    if not leg.get("right") and leg["quantity"] > 0
                )
                verdict = _rollcheck.check(
                    trade,
                    [_rollcheck.parse_leg(x) for x in args.close],
                    [_rollcheck.parse_leg(x) for x in args.open],
                    session=date.fromisoformat(result["session"]),
                    spot=trade["spot"],
                    rules=rules,
                    net_liq=account.get("net_liq"),
                    earnings_date=metrics.get("earnings_date"),
                    shares=shares,
                )
                return {"ok": True, "session": result["session"], "trade": trade["trade_id"], **verdict}
    ids = [t.get("trade_id") for a in result["accounts"] for t in a["trades"]]
    return {"ok": False, "error": f"no trade {args.trade!r} in the {result['session']} snapshot; have {ids}"}


def cmd_model(args) -> dict:
    """Model proposed legs on a name against the stored snapshot (latest by default): the payoff
    before and after, the legs' greeks and worst case, and the caps it would use. Sends nothing."""
    from cherrypick.manage import model as _model

    snapshot = _stored(args.session)
    if snapshot is None:
        return {"ok": False, "error": "no stored snapshot; run `run.py manage` first"}
    rules, _warnings, _source = _rules.load(Path(args.rules) if args.rules else None)
    result = _evaluate.evaluate(snapshot, rules)
    return _model.model(result, snapshot, rules, args.underlying, args.leg, getattr(args, "account", None))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p_eval = sub.add_parser("evaluate")
    p_eval.add_argument("--snapshot", required=True)
    p_eval.add_argument(
        "--rules", default=None, help="override file (default ~/.cherrypick/config/manage.json)"
    )
    p_mark = sub.add_parser("remark")
    p_mark.add_argument(
        "--overlay", required=True, help="the quotes, as the orchestrator's manage-marks read them"
    )
    p_mark.add_argument("--rules", default=None)
    p_re = sub.add_parser("reevaluate")
    p_re.add_argument("--session", default=None)
    p_re.add_argument("--rules", default=None)
    p_rules = sub.add_parser("rules")
    p_rules.add_argument("--rules", default=None)
    p_plans = sub.add_parser("exit-plans")
    p_plans.add_argument("--lists", required=True, help="one day's income-lists file (technicals)")
    p_plans.add_argument("--rules", default=None)
    p_check = sub.add_parser("check-roll")
    p_check.add_argument("--trade", required=True, help="trade id as the page shows it, e.g. GLD or SOFI#2")
    p_check.add_argument(
        "--close", action="append", default=[], help="a held leg to close, '-2 2026-10-23 425C @0.14'"
    )
    p_check.add_argument(
        "--open", action="append", default=[], help="a leg to open, '-2 2026-11-20 415C @2.57'"
    )
    p_check.add_argument("--session", default=None)
    p_check.add_argument("--rules", default=None)
    p_model = sub.add_parser("model")
    p_model.add_argument("--underlying", required=True, help="the name, as the page shows it, e.g. SOXL")
    p_model.add_argument(
        "--leg", action="append", default=[], help="a leg to add, '-1 2026-12-18 46P @ 1.05' (price optional)"
    )
    p_model.add_argument("--session", default=None)
    p_model.add_argument("--rules", default=None)
    p_model.add_argument(
        "--account",
        default=None,
        help="the account to model against, '<login>-<last4>' (default: the designated one)",
    )
    p_trades = sub.add_parser("trades")
    p_trades.add_argument("--session", default=None)
    p_trades.add_argument("--year", default=None, help="total trades closed in this year, e.g. 2026")
    p_trades.add_argument("--apply", action="store_true", help="start or add to the trade-record store")
    p_entry = sub.add_parser("entry-plans")
    p_entry.add_argument("--session", default=None, help="the stored snapshot to read (default: the newest)")
    p_entry.add_argument(
        "--backfill", action="store_true", help="show a plan for each hand trade open before the record began"
    )
    p_entry.add_argument("--apply", action="store_true", help="with --backfill, save them")
    p_entry.add_argument("--rules", default=None)
    p_audit = sub.add_parser("audit")
    p_audit.add_argument("--session", default=None, help="the stored snapshot to read (default: the newest)")
    p_audit.add_argument("--year", default=None, help="only trades closed in this year, and those still open")
    args = parser.parse_args()
    commands = {
        "trades": cmd_trades,
        "entry-plans": cmd_entry_plans,
        "audit": cmd_audit,
        "evaluate": cmd_evaluate,
        "remark": cmd_remark,
        "reevaluate": cmd_reevaluate,
        "rules": cmd_rules,
        "exit-plans": cmd_exit_plans,
        "check-roll": cmd_check_roll,
        "model": cmd_model,
    }
    try:
        result = commands[args.command](args)
    except (OSError, ValueError) as exc:
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    json.dump(result, sys.stdout, indent=2, default=str)
    print()
    sys.exit(0 if result.get("ok", True) is not False else 1)


if __name__ == "__main__":
    main()
