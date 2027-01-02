"""Command-line surface for cherrypick-automations. Every subcommand prints JSON, and every one but `close`
is read-only.

    status     today's arms and their windows, open positions, today's session rows
    positions  every position with its money laid out to add up
    decisions  the narrative journal (--date), the gate that blocked each refused arm
    summary    each arm's closed trades, net and drawdown, and the arms together
    arms       the arms the config resolves to (shipped, with this machine's changes laid over)
    groups-view   every group (switch, start, budget, shares) and every automation by group, each with
               its own switch (the console's Groups page)
    groups-read   every group as one unit: its members' line stacked, net and drawdown against its
               allocation, the most risk held at once against its cap (and each member's against its
               share), the entries the cap or a share refused, and how its members move together
    groups-check  a change to the groups (JSON on stdin: groups, members) checked as the loop loads
               it: its problems, the groups block a save would write and the automations it moves.
               Writes nothing
    entries    each automation's entry funnel from the session register: the sessions it was due, how
               many reached each step of the decision and the causes of the ones that stopped there.
               With --name, one automation's, the run's beside it (--run-reasons: a Builder run's
               summary reasons as JSON) and its latest register rows
    day        one session as it happened (--date, default today or the latest): each automation's
               decision in words and its positions, the money per automation and for the book, the
               estimated settlement of a position past its expiry's close that has not settled, and the
               next session (`day.read`). The console's today page
    open       everything held now: each trade's net after entry costs, its price against the strikes it
               sold, its path since it opened, what would end it, and the most they can lose by automation
               and by closing day (`openread.read`). The console's positions page
    trade      one closed trade as it went (--id): its price and its net while it was open, what it held,
               and the cycles of a rolled long (`closedread.read`). The console's history page
    decided    every decision on the register, and each trade that ended or rolled (`decided.read`).
               `decided-one` (--name, --date) opens one: its tries, its rules and what it opened;
               `decided-rule` (and --from, --to) reads the rule it turned on, on each of its sessions.
               The console's decisions page
    replay     run a replay record file again and say where the decisions differ
    ahead      one automation's next sessions (--name): what its weekdays, event skips and event exits
               do there, its filter gates in words, and its record on each kind of day (`core.ahead`)
    conditions one automation's record by today's market (--name): its closed trades cut by each entry
               session's daily-bar trend and volatility (`core.marketregime`, from the stream cache),
               assembled and stamped by `core.regimecuts`, today's label set against each cut
    check      would the paper loop refuse the config (or, with --stdin, the config text given there)?
               Loads it as the loop does (`config.load_arms`): {ok} or {ok: false, error, path}. Writes
               nothing: no ledger, no stream request. The watchdog runs it ahead of the open, and the
               orchestrator's config save runs it on the candidate text
    reference-check  the Builder's pin of one Builder run as an automation's backtest reference (JSON on
               stdin: name, run; run null to unpin) checked: its problems and the references block a
               save would write. Writes nothing
    retire-check  retire or reinstate one automation (JSON on stdin: name, retired true|false) checked:
               its problems and the keys a save would write (retired, enabled false). Writes nothing
    builder   every automation block by block, each block's backtest label, its start, forward rule,
               backtest suggestion and pinned reference run (the console's Builder page). Config and the
               registry's cache only
    readiness  each automation's three readiness items (JSON on stdin: runs, the finished Builder results
               by automation): a run of it as saved, a pinned reference, the calendar speaking today
               for the labels its skips read. A warning only. Writes nothing
    draft      the Builder's check of one edited automation (JSON on stdin: name, automation): its
               problems, the entry a save would write (always off, its register label kept as stored)
               and its Builder row. Without `automation`, the automation as an editor starts from it.
               Writes nothing
    legs-convert    this machine's automations stored in the older leg spelling (side/right), each with
               its legs in the written one (action/qty/side), and whether converting them would change
               how any automation loads (it must not). Reads only: the orchestrator writes
    builder-schema  every choice the Builder's form offers, from the engine's own tables
    scout-catalog   what the advisor's scout may read: the Builder's schema and worked examples (the
               shipped automations, each entry preset's entry). Reads no config
    scout-known     the trade hash of every automation saved on this machine, so the scout refuses a
               candidate already saved. Hashes only
    scout-structures  the members a signal published on shares becomes (JSON on stdin: automation,
               direction, structures): one per structure of its strategy type, with the settings given.
               Reads no config, writes nothing
    builder-strategy  a strategy's legs and expiry from its settings (JSON on stdin: strategy, settings),
               and a whole automation from it for the Builder. Writes nothing
    builder-entry   an entry preset's entry and the gates of the filters stacked on it (JSON on stdin:
               entry, settings, filters [{filter, settings}]). Writes nothing
    builder-today   one automation (JSON on stdin: name, optionally an unsaved automation) decided now
               as paper would, on a read-only snapshot: the entry and legs it would take, or the
               first failing check, with every check. Writes nothing
    builder-payoff  the structure one automation (JSON on stdin as builder-today) would take and its
               P&L at expiry, on live quotes or else the last session our own recorder holds. Writes
               nothing
    close      ask for open paper positions to be closed by hand (ids as `positions` gives them): the
               loop's next priced tick in the session closes each whole, never rolling, as `manual`,
               before any exit of its automation's own. `--cancel` withdraws a request. All or nothing:
               an id refused `unknown`, `not_open`, `expired` (past its expiry, settle it with
               `paper_loop --settle`) or, on a cancel, `no_request` writes nothing and exits 1. The only
               subcommand that writes, to the ledger's `close_requested_at`
    replay-day the nightly check: a session's recorded ticks through the backtest's decision path, each
               decision or fill that differs listed; exit 1 when any does (a record-less day is 0)

The paper loop's own argv (`python -m cherrypick.automations.paper_loop --once|--interval|--status`) is what
the orchestrator drives.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import config as config_mod


def _print(obj) -> int:
    print(json.dumps(obj, indent=2, default=str))
    return 0


def cmd_status(args) -> int:
    from . import db, paper_loop, provider

    config = config_mod.load_config(args.config)
    arms = config_mod.load_arms(config)
    conn = db.connect_ro(args.db)
    return _print(paper_loop.run_status(config, arms, conn, cache_path=provider.stream_cache_path(config)))


def cmd_positions(args) -> int:
    from . import db

    conn = db.connect_ro(args.db)
    return _print({"ok": True, "positions": db.positions(conn, args.arm, limit=args.limit)})


def _now_et():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("America/New_York"))


def cmd_close(args) -> int:
    from . import db

    conn = db.connect(args.db)
    now = _now_et()
    today = now.date().isoformat()
    refused = []
    for pid in args.position_ids:
        row = conn.execute(
            "SELECT status, expiration, close_requested_at FROM automations_positions WHERE position_id = ?",
            (pid,),
        ).fetchone()
        if row is None:
            refused.append({"position_id": pid, "reason": "unknown"})
        elif row[0] != "open":
            refused.append({"position_id": pid, "reason": "not_open"})
        elif args.cancel and row[2] is None:
            refused.append({"position_id": pid, "reason": "no_request"})
        elif not args.cancel and row[1] < today:
            refused.append(
                {
                    "position_id": pid,
                    "reason": "expired",
                    "message": "past its expiry: it waits on its posted close (paper_loop --settle)",
                }
            )
    if refused:
        print(json.dumps({"ok": False, "refused": refused}, indent=2))
        return 1
    ts = None if args.cancel else now.isoformat(timespec="seconds")
    with conn:
        for pid in args.position_ids:
            db.set_close_request(conn, pid, ts)
    return _print({"ok": True, ("cancelled" if args.cancel else "requested"): list(args.position_ids)})


def cmd_decisions(args) -> int:
    from . import db

    conn = db.connect_ro(args.db)
    sql, params = "SELECT * FROM automations_decisions", []
    if args.date:
        sql += " WHERE trade_date = ?"
        params.append(args.date)
    rows = [dict(r) for r in conn.execute(sql + " ORDER BY trade_date DESC, arm, first_ts", params)]
    return _print({"ok": True, "decisions": rows[: args.limit] if args.limit else rows})


def cmd_summary(args) -> int:
    from . import analytics, db

    return _print({"ok": True, **analytics.summary(db.connect_ro(args.db))})


def cmd_arms(args) -> int:
    config = config_mod.load_config(args.config)
    return _print({"ok": True, "arms": config_mod.load_arms(config)})


def cmd_groups(args) -> int:
    """Each automation group: its switch and its automations, on or off, with their register verdicts.
    Config only, no ledger or cache read (the console's group panel)."""
    config = config_mod.load_config(args.config)
    return _print({"ok": True, "groups": config_mod.group_status(config_mod.load_arms(config), config)})


def cmd_groups_view(args) -> int:
    """Every group with its switch, start, budget and shares, and every automation by group (its own
    switch beside the group's), for the console's Groups page. Config only."""
    from . import groupedit

    return _print({"ok": True, **groupedit.view(config_mod.load_config(args.config))})


def cmd_groups_read(args) -> int:
    """Every group as one unit (`groupread.read`), from the config and the ledger read-only."""
    from . import db, groupread

    config = config_mod.load_config(args.config)
    arms = config_mod.load_arms(config)
    if Path(db.resolve_path(args.db)).exists():
        conn = db.connect_ro(args.db)
        positions = [dict(r) for r in conn.execute("SELECT * FROM automations_positions")]
        register = _final(db.entries(conn))
    else:
        positions, register = [], []
    return _print({"ok": True, **groupread.read(arms, config_mod.groups(config), positions, register)})


def cmd_groups_check(args) -> int:
    """A change to the groups (JSON on stdin: {groups, members}) checked as the loop would load it: its
    problems, the `groups` block a save would write and the automations it moves. Writes nothing."""
    import sys

    from . import groupedit

    try:
        req = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        return _print({"ok": False, "error": f"request is not valid JSON: {exc}"})
    return _print(groupedit.check(config_mod.load_config(args.config), req))


def cmd_retire_check(args) -> int:
    """Retire or reinstate one automation (JSON on stdin: {name, retired: true|false}): the keys a save would
    write (`drafts.retire`). Writes nothing."""
    import sys

    from cherrypick.core.clock import now_et

    from . import drafts

    try:
        req = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        return _print({"ok": False, "error": f"request is not valid JSON: {exc}"})
    if not isinstance(req, dict):
        return _print({"ok": False, "error": "request: an object with name and retired"})
    config = config_mod.load_config(args.config)
    return _print(drafts.retire(config, req.get("name"), req.get("retired"), now_et().date()))


def cmd_reference_check(args) -> int:
    """The Builder's pin of a backtest reference (JSON on stdin: {name, run}, run null to unpin) checked:
    its problems and the `references` block a save would write. Writes nothing."""
    import sys

    from . import references

    try:
        req = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        return _print({"ok": False, "error": f"request is not valid JSON: {exc}"})
    return _print(references.check(config_mod.load_config(args.config), req))


def _final(rows: list[dict]) -> list[dict]:
    """The register as it stands now: a finished session's `pending` row reads as `missed`."""
    from cherrypick.core.clock import minute_of_day, now_et

    from . import entries

    now = now_et()
    return entries.final(rows, today=now.date(), now_minute=minute_of_day(now))


def _register(db_path: str | None) -> list[dict]:
    """Every register row, or none when the ledger does not exist yet. Read-only."""
    from . import db

    if not Path(db.resolve_path(db_path)).exists():
        return []
    return _final(db.entries(db.connect_ro(db_path)))


def cmd_entries(args) -> int:
    from . import entries

    rows = _register(args.db)
    if args.name:
        try:
            run = json.loads(args.run_reasons) if args.run_reasons else None
        except json.JSONDecodeError as exc:
            return _print({"ok": False, "error": f"--run-reasons is not valid JSON: {exc}"})
        if run is not None and not isinstance(run, dict):
            return _print({"ok": False, "error": "--run-reasons must be an object of reason: sessions"})
        return _print({"ok": True, **entries.one(args.name, rows, run)})
    arms = config_mod.load_arms(config_mod.load_config(args.config))
    return _print(
        {"ok": True, "steps": [k for k, _ in entries.STEPS], "automations": entries.view(arms, rows)}
    )


def cmd_ahead(args) -> int:
    """One automation's next sessions (`ahead.ahead`), with its per-session nets over the module's
    current measurement era (`core.compare`) for its record on each kind of day. Read only."""
    from datetime import date

    from cherrypick.core import compare
    from cherrypick.core.clock import now_et

    from . import ahead, events

    config = config_mod.load_config(args.config)
    arms = config_mod.load_arms(config)
    if args.name not in arms:
        return _print({"ok": False, "error": f"no automation named {args.name!r}"})
    start = date.fromisoformat(args.start) if args.start else now_et().date()
    calendar = events.load_calendar((config.get("events") or {}).get("path"))
    comp = compare.module_comparison("automations", session=start.isoformat())
    row = next((a for a in comp.get("arms") or [] if a.get("arm") == args.name), None)
    nets = [(s, n) for s, n in (row or {}).get("session_nets") or []]
    return _print(
        {
            "ok": True,
            "module": "automations",
            "arm": args.name,
            "era_start": (comp.get("era") or {}).get("start"),
            **ahead.ahead(arms[args.name], calendar, start, nets),
        }
    )


def cmd_conditions(args) -> int:
    """One automation's record in today's market conditions (`conditions.cut`). Reads the automations
    ledger and the stream cache, both read-only; derives every label, stores none."""
    from cherrypick.core import compare, streamcache
    from cherrypick.core import ledgers as core_ledgers
    from cherrypick.core.clock import now_et, now_iso

    from . import conditions, db

    arms = config_mod.load_arms(config_mod.load_config(args.config))
    if args.name not in arms:
        return _print({"ok": False, "error": f"no automation named {args.name!r}"})
    session = args.session or now_et().date().isoformat()
    comp = compare.module_comparison("automations", session=session)
    era_start = (comp.get("era") or {}).get("start")
    trades: list[dict] = []
    if Path(db.resolve_path(args.db)).exists():
        conn = db.connect_ro(args.db)
        try:
            trades = [r for r in core_ledgers.READERS["automations_trade"](conn) if r.get("arm") == args.name]
        finally:
            conn.close()
    symbol = arms[args.name].get("symbol")
    symbols = sorted(
        {str(t["symbol"]) for t in trades if t.get("symbol")} | ({str(symbol)} if symbol else set())
    )
    by_symbol: dict[str, dict] = {}
    today: dict[str, dict] = {}
    cache = streamcache.cache_path()
    sc = streamcache.connect_ro(cache) if Path(cache).exists() else None
    try:
        for s in symbols:
            bars = streamcache.daily_bars(sc, s, through=session) if sc is not None else []
            by_symbol[s], today[s] = conditions.labels(bars, session)
    finally:
        if sc is not None:
            sc.close()
    doc = conditions.cut(args.name, symbol, trades, by_symbol, today, session, era_start, now_iso())
    return _print({"ok": True, **doc})


def cmd_day(args) -> int:
    """One session as it happened (`day.read`): each automation's decision and positions, the book's
    money, the settling estimates and the next session. The ledger read-only; no ledger is an empty day."""
    from datetime import date

    from cherrypick.core.clock import minute_of_day, now_et

    from . import day as day_mod
    from . import db

    if args.date:
        try:
            date.fromisoformat(args.date)
        except ValueError:
            return _print({"ok": False, "error": f"--date {args.date!r} is not YYYY-MM-DD"})
    try:
        arms = config_mod.load_arms(config_mod.load_config(args.config))
    except ValueError as exc:
        return _print({"ok": False, "error": f"arms: {exc}"})
    if not Path(db.resolve_path(args.db)).exists():
        return _print({"ok": True, "absent": True, "session": args.date, "sessions": [], "cards": []})
    now = now_et()
    conn = db.connect_ro(args.db)
    try:
        return _print(
            day_mod.read(arms, conn, session=args.date, today=now.date(), now_minute=minute_of_day(now))
        )
    finally:
        conn.close()


def cmd_open(args) -> int:
    """Everything held now (`openread.read`). The ledger read-only; no ledger holds nothing."""
    from cherrypick.core.clock import minute_of_day, now_et

    from . import db, openread

    try:
        config = config_mod.load_config(args.config)
        arms = config_mod.load_arms(config)
        every = float(config_mod.defaults(config)["mark_interval_minutes"])
    except ValueError as exc:
        return _print({"ok": False, "error": f"arms: {exc}"})
    if not Path(db.resolve_path(args.db)).exists():
        return _print({"ok": True, "absent": True, "trades": []})
    now = now_et()
    conn = db.connect_ro(args.db)
    try:
        return _print(
            openread.read(arms, conn, today=now.date(), now_minute=minute_of_day(now), mark_minutes=every)
        )
    finally:
        conn.close()


def cmd_trade(args) -> int:
    """One closed trade as it went (`closedread.read`). The ledger read-only; no ledger holds no trade."""
    from . import closedread, db

    try:
        every = float(config_mod.defaults(config_mod.load_config(args.config))["mark_interval_minutes"])
    except ValueError as exc:
        return _print({"ok": False, "error": f"arms: {exc}"})
    if not Path(db.resolve_path(args.db)).exists():
        return _print({"ok": True, "found": False})
    conn = db.connect_ro(args.db)
    try:
        return _print(closedread.read(conn, args.id, mark_minutes=every))
    finally:
        conn.close()


def _decided(args, read) -> int:
    """A decisions read: `read(decided, arms, conn, now)` over the ledger read-only and the minute record. No
    ledger has decided nothing."""
    from datetime import date

    from cherrypick.core.clock import minute_of_day, now_et

    from . import db, decided

    for flag in ("date", "first", "last"):
        value = getattr(args, flag, None)
        try:
            if value is not None:
                date.fromisoformat(value)
        except ValueError:
            return _print({"ok": False, "error": f"{value!r} is not YYYY-MM-DD"})
    try:
        arms = config_mod.load_arms(config_mod.load_config(args.config))
    except ValueError as exc:
        return _print({"ok": False, "error": f"arms: {exc}"})
    if not Path(db.resolve_path(args.db)).exists():
        return _print({"ok": True, "absent": True})
    now = now_et()
    conn = db.connect_ro(args.db)
    try:
        return _print(read(decided, arms, conn, {"today": now.date(), "now_minute": minute_of_day(now)}))
    finally:
        conn.close()


def cmd_decided(args) -> int:
    """Every decision, and every trade that ended or rolled (`decided.read`)."""
    from . import record

    recorded = {p.stem for p in record.replay_dir().glob("*.jsonl")}
    return _decided(args, lambda d, arms, conn, now: d.read(arms, conn, recorded=recorded, **now))


def cmd_decided_one(args) -> int:
    """One decision opened (`decided.one`)."""
    from . import record

    where = record.replay_dir()
    return _decided(
        args, lambda d, arms, conn, now: d.one(arms, conn, args.name, args.date, directory=where, **now)
    )


def cmd_decided_rule(args) -> int:
    """The rule one decision turned on, on each session (`decided.rule`)."""
    from . import record

    where = record.replay_dir()
    return _decided(
        args,
        lambda d, arms, conn, now: d.rule(
            conn, args.name, args.date, directory=where, first=args.first, last=args.last, **now
        ),
    )


def cmd_replay(args) -> int:
    from . import events, record

    config = config_mod.load_config(args.config)
    results = record.replay_file(Path(args.file), events.load_calendar(), costs=config)
    differs = [r for r in results if r["recorded"] != r["replayed"]]
    return _print({"ok": True, "ticks": len(results), "differ": differs})


def cmd_builder(args) -> int:
    from cherrypick.core.clock import now_et

    from . import enrollment, groupedit, paper_loop

    config = config_mod.load_config(args.config)
    arms = config_mod.load_arms(config)
    today = now_et().date()
    # The state the Groups page gives each one, so the two pages never disagree on what is on.
    groups = groupedit.view(config)
    members = [*groups["ungrouped"], *(m for g in groups["groups"] for m in g["members"])]
    states = {m["name"]: m["state"] for m in members}
    suggestions = paper_loop.backtest_suggestions(arms, today)
    from . import references

    try:
        pinned = references.references(config)
    except ValueError:
        pinned = {}
    rows = [
        {
            **enrollment.builder_view(a, suggestions.get(n)),
            "state": states.get(n),
            "reference": pinned.get(n),
        }
        for n, a in sorted(arms.items())
    ]
    return _print(
        {"ok": True, "date": today.isoformat(), "blocks": list(enrollment.BLOCKS), "automations": rows}
    )


def cmd_readiness(args) -> int:
    """Each automation's readiness (JSON on stdin: {runs: {automation: [finished Builder results, each
    with the automation it stored]}}; without `runs` the run item reads unknown). Reads only."""
    import sys

    from cherrypick.core.clock import now_et

    from . import events, readiness, references

    try:
        req = json.loads(sys.stdin.read() or "{}")
    except ValueError as e:
        return _print({"ok": False, "error": f"stdin is not JSON: {e}"}) or 1
    runs = req.get("runs") if isinstance(req, dict) else None
    config = config_mod.load_config(args.config)
    arms = config_mod.load_arms(config)
    try:
        pinned = references.references(config)
    except ValueError:
        pinned = None
    calendar = events.load_calendar((config.get("events") or {}).get("path"))
    today = now_et().date()
    rows = readiness.read(arms, runs if isinstance(runs, dict) else None, pinned, calendar, today)
    return _print({"ok": True, "date": today.isoformat(), "automations": rows})


def cmd_draft(args) -> int:
    import sys

    from cherrypick.core.clock import now_et

    from . import drafts

    try:
        req = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        return _print({"ok": False, "error": f"request is not valid JSON: {exc}"})
    if not isinstance(req, dict):
        return _print({"ok": False, "error": "request: an object with name and automation"})
    config = config_mod.load_config(args.config)
    name = req.get("name")
    if "automation" not in req:
        spec = drafts.editable(config, name) if isinstance(name, str) else None
        return _print({"ok": True, "name": name, "automation": spec})
    return _print(drafts.draft(config, name, req["automation"], now_et().date()))


def cmd_scout_catalog(args) -> int:
    from . import scoutcatalog

    return _print(scoutcatalog.catalog())


def cmd_scout_known(args) -> int:
    from . import scoutcatalog

    return _print(scoutcatalog.known(config_mod.load_config(args.config)))


def cmd_scout_structures(args) -> int:
    import sys

    from . import strategytypes

    try:
        req = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        return _print({"ok": False, "error": f"request is not valid JSON: {exc}"})
    return _print(strategytypes.answer(req))


def cmd_legs_convert(args) -> int:
    from . import drafts

    return _print(drafts.leg_conversion(config_mod.load_config(args.config)))


def cmd_builder_strategy(args) -> int:
    import sys

    from . import builderform

    try:
        req = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        return _print({"ok": False, "error": f"request is not valid JSON: {exc}"})
    if not isinstance(req, dict) or not isinstance(req.get("settings", {}), dict):
        return _print({"ok": False, "error": "request: an object with strategy and, optionally, settings"})
    return _print(builderform.strategy_answer(str(req.get("strategy", "")), req.get("settings") or {}))


def cmd_builder_entry(args) -> int:
    import sys

    from . import builderform

    try:
        req = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        return _print({"ok": False, "error": f"request is not valid JSON: {exc}"})
    filters = req.get("filters", []) if isinstance(req, dict) else None
    if (
        not isinstance(req, dict)
        or not isinstance(req.get("settings", {}), dict)
        or not isinstance(filters, list)
        or not all(isinstance(f, dict) and isinstance(f.get("settings", {}), dict) for f in filters)
    ):
        return _print({"ok": False, "error": "request: an object with entry, settings and filters"})
    return _print(builderform.entry_answer(str(req.get("entry", "")), req.get("settings") or {}, filters))


def cmd_builder_schema(args) -> int:
    from . import builderform

    return _print(builderform.schema())


def cmd_builder_today(args) -> int:
    return _builder_read(args, "today")


def cmd_builder_payoff(args) -> int:
    return _builder_read(args, "payoff")


def _builder_read(args, kind: str) -> int:
    """One automation (JSON on stdin: name, optionally an unsaved automation) read now on a read-only
    snapshot: `builderform.today` or `builderform.payoff`. Writes nothing."""
    import sqlite3
    import sys

    from cherrypick.core.clock import now_et

    from . import builderform, db, events, provider

    try:
        req = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        return _print({"ok": False, "error": f"request is not valid JSON: {exc}"})
    if not isinstance(req, dict):
        return _print({"ok": False, "error": "request: an object with name and, optionally, automation"})
    config = config_mod.load_config(args.config)
    arm, problems = builderform.resolve(config, req.get("name"), req.get("automation"))
    if arm is None:
        return _print({"ok": True, "name": req.get("name"), "state": "invalid", "problems": problems})
    try:
        conn = db.connect_ro(args.db)
    except (OSError, sqlite3.Error) as exc:  # no ledger yet is an answer, not a crash
        return _print({"ok": True, "name": arm["name"], "state": "no_ledger", "reason": str(exc)})
    try:
        evts = events.load_calendar((config.get("events") or {}).get("path"))
        out = getattr(builderform, kind)(
            config, arm, now_et(), conn=conn, cache_path=provider.stream_cache_path(config), evts=evts
        )
    finally:
        conn.close()
    return _print(out)


def cmd_check(args) -> int:
    """Would the paper loop refuse the config (or, with --stdin, the candidate text given there)? Loads
    it as the loop does and writes nothing. Always exits 0: the answer is `ok`."""
    import sys

    from . import configcheck

    # UTF-8 whatever the console's code page: the orchestrator writes the candidate that way.
    text = sys.stdin.buffer.read().decode("utf-8", errors="replace") if args.stdin else None
    return _print(configcheck.check(args.config, text))


def cmd_replay_day(args) -> int:
    from datetime import date

    from cherrypick.core import calendar as cal
    from cherrypick.core.clock import now_et

    from . import events, record

    config = config_mod.load_config(args.config)
    day = date.fromisoformat(args.date) if args.date else now_et().date()
    if not args.date and not cal.is_trading_day(day):
        day = cal.previous_trading_day(day)
    path = record.replay_dir() / f"{day.isoformat()}.jsonl"
    if not path.exists():
        _print({"ok": True, "session": day.isoformat(), "record": False, "differ": []})
        return 0
    calendar = events.load_calendar((config.get("events") or {}).get("path"))
    out = record.compare_day(path, calendar, costs=config)
    _print({"ok": True, "record": True, **out})
    return 1 if out["differ"] else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="automations", description="cherrypick-automations (paper-only)")
    ap.add_argument("--config")
    ap.add_argument("--db")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    p = sub.add_parser("positions")
    p.add_argument("--arm")
    p.add_argument("--limit", type=int)
    p.set_defaults(fn=cmd_positions)
    p = sub.add_parser("decisions")
    p.add_argument("--date")
    p.add_argument("--limit", type=int)
    p.set_defaults(fn=cmd_decisions)
    sub.add_parser("summary").set_defaults(fn=cmd_summary)
    sub.add_parser("arms").set_defaults(fn=cmd_arms)
    sub.add_parser("groups").set_defaults(fn=cmd_groups)
    sub.add_parser("groups-view").set_defaults(fn=cmd_groups_view)
    sub.add_parser("groups-check").set_defaults(fn=cmd_groups_check)
    sub.add_parser("groups-read").set_defaults(fn=cmd_groups_read)
    p = sub.add_parser("check")
    p.add_argument("--stdin", action="store_true", help="check the config text on stdin, not the file")
    p.set_defaults(fn=cmd_check)
    sub.add_parser("reference-check").set_defaults(fn=cmd_reference_check)
    sub.add_parser("retire-check").set_defaults(fn=cmd_retire_check)
    p = sub.add_parser("ahead")
    p.add_argument("--name", required=True)
    p.add_argument("--start", help="ISO date; default today (ET)")
    p.set_defaults(fn=cmd_ahead)
    p = sub.add_parser("conditions")
    p.add_argument("--name", required=True)
    p.add_argument("--session", help="ISO date; default today (ET)")
    p.set_defaults(fn=cmd_conditions)
    p = sub.add_parser("entries")
    p.add_argument("--name")
    p.add_argument("--run-reasons", dest="run_reasons")
    p.set_defaults(fn=cmd_entries)
    sub.add_parser("open").set_defaults(fn=cmd_open)
    p = sub.add_parser("trade")
    p.add_argument("--id", required=True, help="a closed trade's position id")
    p.set_defaults(fn=cmd_trade)
    sub.add_parser("decided").set_defaults(fn=cmd_decided)
    for command, fn in (("decided-one", cmd_decided_one), ("decided-rule", cmd_decided_rule)):
        p = sub.add_parser(command)
        p.add_argument("--name", required=True, help="an automation")
        p.add_argument("--date", required=True, help="YYYY-MM-DD: the session it decided on")
        if fn is cmd_decided_rule:
            p.add_argument("--from", dest="first", help="YYYY-MM-DD: the first session to read")
            p.add_argument("--to", dest="last", help="YYYY-MM-DD: the last")
        p.set_defaults(fn=fn)
    p = sub.add_parser("day")
    p.add_argument("--date", help="YYYY-MM-DD; default today, or the latest session the ledger holds")
    p.set_defaults(fn=cmd_day)
    p = sub.add_parser("replay")
    p.add_argument("file")
    p.set_defaults(fn=cmd_replay)
    sub.add_parser("builder").set_defaults(fn=cmd_builder)
    sub.add_parser("readiness").set_defaults(fn=cmd_readiness)
    sub.add_parser("draft").set_defaults(fn=cmd_draft)
    sub.add_parser("builder-schema").set_defaults(fn=cmd_builder_schema)
    sub.add_parser("scout-catalog").set_defaults(fn=cmd_scout_catalog)
    sub.add_parser("scout-known").set_defaults(fn=cmd_scout_known)
    sub.add_parser("scout-structures").set_defaults(fn=cmd_scout_structures)
    sub.add_parser("builder-strategy").set_defaults(fn=cmd_builder_strategy)
    sub.add_parser("builder-entry").set_defaults(fn=cmd_builder_entry)
    sub.add_parser("legs-convert").set_defaults(fn=cmd_legs_convert)
    sub.add_parser("builder-today").set_defaults(fn=cmd_builder_today)
    sub.add_parser("builder-payoff").set_defaults(fn=cmd_builder_payoff)
    p = sub.add_parser("close")
    p.add_argument("position_ids", nargs="+", metavar="position_id")
    p.add_argument("--cancel", action="store_true", help="withdraw the close request")
    p.set_defaults(fn=cmd_close)
    p = sub.add_parser("replay-day")
    p.add_argument("--date", help="YYYY-MM-DD; default today, or the last trading day")
    p.set_defaults(fn=cmd_replay_day)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
