"""Command-line surface for cherrypick-ladder. Every subcommand prints JSON, and all but `backfill` are
read-only.

    status     today's reference closes, each arm's next buy level, open lots
    check      would the paper loop stop on its config? (the watchdog's `config_check_argv`)
    lots       every lot with its money laid out to add up (--arm, --open, --closed)
    summary    each arm's forward read: lots, net, holds, what is still open, each held lot's mark
               (`open_lots`, `source` session or overnight): the bid the paper loop last recorded, or
               off the loop's session the stream cache's overnight bid when fresher (display only)
               (--live: the live ledger, marked from paper's record the same way; unmarked where none)
    performance  each arm's path to its total, sold and open, a session at a time, how far below its best
               it fell and what it tied up (--since a day; --live: the live ledger, marked at paper's
               session bids, beside its paper twin); a session with no bid is a gap
    costs      what fees took from each arm, and the quote at each fill of live's paper twin (--live: the
               live ledger's fees by source and side, and its fills beside the twin's, lot by lot)
    changes    each arm against the one it changes a rule of, over the lots bought since both ran, with the
               gap per session and its range to the last session over, the lots behind the gap, what a
               falling target has done, and the rules changed on record
               (--live: what live trades by, and what changed on its own record)
    guide      the rule as the settings have it now, paper's and live's, and one made-up week worked by it,
               for the console's help tab; opens no ledger
    shadow     each armed day's live buys (dry-run or placed) against paper's arm that day (--arm, --since,
               --live-db); both ledgers read only
    pair-compare  a paper pair's lots (--login, its `on` stage) beside the real ladder's and paper's twin,
               by buy level, with the settings that differ (--since); every ledger read only
    day        one session as what happened: fills folded across arms, each arm's money, quote gaps,
               the next buys (--date, default the latest; --live for the live ledger's session)
    held       every open lot now at its fund's bid, how far from its sale and how low it has been, and the
               room each arm's limits leave (--live: the live lots, working sells and loss limit)
    arms       how the arms differ: each one's rule, its levels now, what it waits for and what it has made
               (--live: live's rule and limits, beside its paper twin over the days both ran)
    decisions  one session's log, whether the loop checked every minute, and the buys skipped: a price that
               reached a step with no lot bought there (--date; --live: worked out from paper's prices,
               with how each order ended and the alerts, since live's first order)
    sold       every lot sold, and what each arm's sold and open lots come to (--from and --to by the day
               sold, --fund, --live); a range of days leaves the open lots and the total out
    sold-lot   the bids recorded while one sold lot was held, and the lowest (--id, --live)
    arm-settings  each declared arm's settings in words, for the console's Compare › settings
    backfill   replay the latest session for a follower arm that joined late, from paper's recorded ticks
               (--arm, --date, --replace, --dry-run); writes the paper ledger, under the loop's lock,
               after a backup beside it; exits 1 on a refusal

The paper loop's own argv (`python -m cherrypick.ladder.paper_loop --once|--interval|--status`) is
what the orchestrator drives. Keep these JSON shapes stable: the console will read them.
"""

from __future__ import annotations

import argparse
import json
import pathlib

_PKG_ROOT = str(pathlib.Path(__file__).resolve().parents[3])

from cherrypick.core import home as _core_home  # noqa: E402
from cherrypick.core.clock import ET, iso_date, now_et  # noqa: E402


def load_config(path: str | None = None) -> dict:
    return _core_home.load_module_config("ladder", _PKG_ROOT, path)


def _print(obj) -> int:
    print(json.dumps(obj, indent=2, default=str))
    return 0


def cmd_status(args) -> int:
    from cherrypick.ladder import db, paper_loop, provider

    config = load_config(args.config)
    conn = db.connect_ro(args.db)
    return _print(paper_loop.run_status(config, conn, cache_path=provider.stream_cache_path(config)))


def cmd_lots(args) -> int:
    from cherrypick.ladder import db

    status = "open" if args.open else "closed" if args.closed else None
    conn = db.connect_ro(args.db)
    return _print({"ok": True, "lots": db.positions(conn, args.arm, status=status, limit=args.limit)})


def _overnight(config: dict, conn, also: tuple[str, ...] = ()) -> tuple[bool, dict[str, dict]]:
    """(in_session, {fund: {bid, at}}) for `summary`'s marks. In the paper loop's session the loop's
    own record is the mark, so no quote is read. Off-session, each held fund's usable quote (and
    each fund's in `also`) from the stream cache at `analytics.OVERNIGHT_MAX_QUOTE_AGE_SECONDS`, its
    `at` the quote's time in ET.
    Read only: the cache opens `?mode=ro`, and nothing here trades or gates on it."""
    import time
    from datetime import datetime

    from cherrypick.core import calendar as _cal

    from cherrypick.ladder import analytics, paper_loop, provider

    when = now_et()
    if _cal.is_trading_day(when.date()) and paper_loop.in_hours(when, paper_loop.defaults(config)):
        return True, {}
    path = provider.stream_cache_path(config)
    funds = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM ladder_positions WHERE status = 'open'")]
    out = {}
    for fund in dict.fromkeys([*funds, *also]):
        q = provider.quote(path, fund, max_quote_age_seconds=analytics.OVERNIGHT_MAX_QUOTE_AGE_SECONDS)
        if q is not None:
            at = datetime.fromtimestamp(time.time() - q["age_seconds"], ET).isoformat(timespec="seconds")
            out[fund] = {"bid": q["bid"], "at": at}
    return False, out


def _config(args) -> dict:
    """The config a read works from: with `--login`, that real account's own view of it."""
    from cherrypick.ladder import live_account

    config = load_config(args.config)
    login = live_account.login()
    return config if login is None else live_account.config_view(config, login)


def cmd_summary(args) -> int:
    from cherrypick.ladder import analytics, db, live_db, live_gates

    config = _config(args)
    if not args.live:
        conn = db.connect_ro(args.db)
        in_session, quotes = _overnight(config, conn)
        return _print(
            {
                "ok": True,
                **analytics.summary(conn, args.arm, quotes=quotes, in_session=in_session),
                "breaks": db.measurement_breaks(conn),
            }
        )
    live_path = args.live_db or live_db.live_db_path()
    if not pathlib.Path(live_path).exists():
        return _print({"ok": False, "error": f"no live ledger at {live_path}: the live loop has not ticked"})
    # The arm the live block runs, so a reader can name it before its first lot.
    live_arm = str(live_gates.live_block(config).get("arm") or "").strip() or None
    paper_path = db.resolve_path(args.db)
    live = live_db.connect_ro(live_path)
    paper = db.connect_ro(paper_path) if pathlib.Path(paper_path).exists() else None
    try:
        in_session, quotes = _overnight(config, live)
        return _print(
            {
                "ok": True,
                "mode": "live",
                "live_arm": live_arm,
                **analytics.live_summary(live, paper, args.arm, quotes=quotes, in_session=in_session),
                "breaks": db.measurement_breaks(live) if _has_breaks(live) else [],
            }
        )
    finally:
        live.close()
        if paper is not None:
            paper.close()


def _has_breaks(conn) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'measurement_breaks'"
        ).fetchone()
        is not None
    )


def _positive(value) -> float | None:
    return (
        float(value)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0
        else None
    )


def _shadow_lot_dollars(config: dict, block: dict, arm: str, funds: list) -> dict:
    """The lot sizes `ladder shadow` shows beside its verdicts, for each fund, as each side resolves them
    from the config now: live's (`live.lot_dollars`, or the fund's ladder's own) and paper's (the arm's, then
    the fund's own). An arm that is not an enabled one, or a size that is not a positive number, is None."""
    from cherrypick.ladder import live_gates, paper_loop, stream_request

    params = paper_loop.arms(config).get(arm)
    spec = stream_request.names(config)
    names = {str(f).strip().upper() for f in funds}
    paper = {
        n: None
        if params is None
        else _positive(paper_loop.name_params(params, spec.get(n, {}), n)["lot_dollars"])
        for n in names
    }
    live = {n: _positive(live_gates.ladder(block, n)["lot_dollars"]) for n in names}
    return {"live_lot_dollars": live, "paper_lot_dollars": paper}


def _twin(config: dict) -> str | None:
    """The follower that runs now (paper's twin of live), or None; never fails the report."""
    from cherrypick.ladder import paper_loop

    try:
        return paper_loop.twin_arm(config)
    except Exception:  # noqa: BLE001 - only picks the default arm; the report reads what it can
        return None


def cmd_shadow(args) -> int:
    from cherrypick.ladder import db, live_db, live_gates, shadow

    config = _config(args)
    block = live_gates.live_block(config)
    arm = args.arm or _twin(config) or str(block.get("arm") or "").strip() or live_gates.DEFAULT_ARM
    funds = block.get("symbols") if isinstance(block.get("symbols"), list) else []
    live_path = args.live_db or live_db.live_db_path()
    if not pathlib.Path(live_path).exists():
        # The live ledger exists only once the live loop has ticked: nothing to compare is an answer.
        return _print({"ok": False, "error": f"no live ledger at {live_path}: the live loop has not ticked"})
    live = live_db.connect_ro(live_path)
    try:
        paper = db.connect_ro(args.db)
        try:
            try:
                sizes = _shadow_lot_dollars(config, block, arm, funds)
            except (AttributeError, TypeError, ValueError):
                sizes = {}  # only shown beside the verdicts: unreadable, they show null
            return _print(shadow.report(live, paper, arm=arm, funds=funds, since=args.since, **sizes))
        finally:
            paper.close()
    finally:
        live.close()


def cmd_pair_compare(args) -> int:
    from cherrypick.ladder import live_account, pair_compare

    try:
        return _print(pair_compare.compare(load_config(args.config), args.login, args.since))
    except live_account.LiveAccountError as exc:
        _print({"ok": False, "error": str(exc)})
        return 1


def cmd_backfill(args) -> int:
    from cherrypick.ladder import db, paper_loop

    out = paper_loop.replay_session(
        load_config(args.config),
        args.db or db.resolve_path(),
        arm=args.arm,
        day=args.date,
        replace=args.replace,
        dry_run=args.dry_run,
    )
    _print(out)
    return 0 if out.get("ok") else 1


def cmd_day(args) -> int:
    from cherrypick.ladder import day, db, live_db

    config = _config(args)
    paper = db.connect_ro(args.db)
    try:
        if not args.live:
            return _print(day.paper_day(config, paper, args.date))
        live_path = args.live_db or live_db.live_db_path()
        if not pathlib.Path(live_path).exists():
            return _print(
                {"ok": False, "error": f"no live ledger at {live_path}: the live loop has not ticked"}
            )
        live = live_db.connect_ro(live_path)
        try:
            return _print(day.live_day(config, live, paper, args.date))
        finally:
            live.close()
    finally:
        paper.close()


def _read_ledger(args, of_paper, of_live) -> int:
    """Print `of_paper(paper)`, or with `--live` `of_live(live, paper)`, `paper` None where it has no file.
    Every ledger opens read only and is closed."""
    from cherrypick.ladder import db, live_db

    if not args.live:
        conn = db.connect_ro(args.db)
        try:
            return _print(of_paper(conn))
        finally:
            conn.close()
    live_path = args.live_db or live_db.live_db_path()
    if not pathlib.Path(live_path).exists():
        return _print({"ok": False, "error": f"no live ledger at {live_path}: the live loop has not ticked"})
    paper_path = db.resolve_path(args.db)
    live = live_db.connect_ro(live_path)
    paper = db.connect_ro(paper_path) if pathlib.Path(paper_path).exists() else None
    try:
        return _print(of_live(live, paper))
    finally:
        live.close()
        if paper is not None:
            paper.close()


def _marking(config: dict, conn) -> dict:
    in_session, quotes = _overnight(config, conn)
    return {"in_session": in_session, "quotes": quotes}


def cmd_held(args) -> int:
    from cherrypick.ladder import held

    config = _config(args)
    return _read_ledger(
        args,
        lambda paper: held.paper_held(config, paper, **_marking(config, paper)),
        lambda live, paper: held.live_held(config, live, paper, **_marking(config, live)),
    )


def cmd_arms(args) -> int:
    from cherrypick.ladder import arms, stream_request

    config = _config(args)

    def marking(conn) -> dict:
        # Every fund's bid, held or not: the next buy is measured from it.
        in_session, quotes = _overnight(config, conn, tuple(stream_request.names(config)))
        return {"in_session": in_session, "quotes": quotes}

    return _read_ledger(
        args,
        lambda paper: arms.paper_arms(config, paper, **marking(paper)),
        lambda live, paper: arms.live_arms(config, live, paper, **marking(live)),
    )


def cmd_performance(args) -> int:
    from cherrypick.ladder import performance, stream_request

    config = _config(args)

    def marking(conn) -> dict:
        # Every fund's bid: the twin can hold a fund live does not.
        in_session, quotes = _overnight(config, conn, tuple(stream_request.names(config)))
        return {"since": args.since, "in_session": in_session, "quotes": quotes}

    return _read_ledger(
        args,
        lambda paper: performance.paper_performance(config, paper, **marking(paper)),
        lambda live, paper: performance.live_performance(config, live, paper, **marking(live)),
    )


def cmd_costs(args) -> int:
    from cherrypick.ladder import costs, stream_request

    config = _config(args)

    def marking(conn) -> dict:
        # Every fund's bid: the twin can hold a fund live does not.
        in_session, quotes = _overnight(config, conn, tuple(stream_request.names(config)))
        return {"in_session": in_session, "quotes": quotes}

    return _read_ledger(
        args,
        lambda paper: costs.paper_costs(config, paper, **marking(paper)),
        lambda live, paper: costs.live_costs(config, live, paper, **marking(live)),
    )


def cmd_changes(args) -> int:
    from cherrypick.ladder import changes

    config = _config(args)
    return _read_ledger(
        args,
        lambda paper: changes.paper_changes(config, paper),
        lambda live, _paper: changes.live_changes(config, live),
    )


def cmd_guide(args) -> int:
    from cherrypick.ladder import guide

    try:
        config, unread = load_config(args.config), None
        if not isinstance(config, dict):
            config, unread = None, "the settings file does not hold a settings object"
    except (OSError, ValueError, SystemExit):
        # A missing or half-written file: the rest is still worth saying.
        config, unread = None, "the settings file could not be read"
    return _print(guide.guide(config, unread))


def cmd_decisions(args) -> int:
    from cherrypick.ladder import decisions

    config = _config(args)
    return _read_ledger(
        args,
        lambda paper: decisions.paper_decisions(config, paper, args.date),
        lambda live, paper: decisions.live_decisions(config, live, paper, args.date),
    )


def cmd_sold(args) -> int:
    from cherrypick.ladder import sold

    config = _config(args)
    asked = {"date_from": args.date_from, "date_to": args.date_to, "fund": args.fund}
    return _read_ledger(
        args,
        lambda paper: sold.paper_sold(config, paper, **asked, **_marking(config, paper)),
        lambda live, paper: sold.live_sold(config, live, paper, **asked, **_marking(config, live)),
    )


def cmd_sold_lot(args) -> int:
    from cherrypick.ladder import sold

    def answer(conn, prices) -> dict:
        path = sold.lot_path(conn, args.id, prices=prices)
        return {"ok": False, "error": "no such sold lot"} if path is None else {"ok": True, **path}

    return _read_ledger(args, lambda paper: answer(paper, paper), answer)


def cmd_check(args) -> int:
    """Would the paper loop stop on this config? Its own config steps, run ahead of the open; writes
    nothing (`core.configcheck`). Exit 0 with the answer either way: the answer is the verdict."""
    from cherrypick.core import configcheck

    from cherrypick.ladder import live_account, other_accounts, paper_loop

    with configcheck.silenced(paper_loop):
        answer = configcheck.check(
            _core_home.module_config_source("ladder", _PKG_ROOT, args.config),
            lambda: load_config(args.config),
            [paper_loop.config_steps],
        )
    # A bad entry stops only its own live loop, never the paper loop, so it does not turn the verdict.
    bad = live_account.problems(load_config(args.config)) if answer["ok"] else []
    if bad:
        answer["live_accounts"] = bad
    notes = []
    if answer["ok"]:
        with configcheck.silenced(paper_loop):
            notes = paper_loop.skipped_arms(load_config(args.config))
            notes += paper_loop.unread_levels(load_config(args.config))
        notes += other_accounts.notes(load_config(args.config))
    if notes:
        answer["notes"] = notes
    return _print(answer)


def cmd_arm_settings(args) -> int:
    from cherrypick.ladder import armwords

    return _print(armwords.read(args.config))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ladder", description="cherrypick-ladder: the read side, and backfill")
    ap.add_argument("--config")
    ap.add_argument("--db")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    p = sub.add_parser("lots")
    p.add_argument("--arm")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--open", action="store_true")
    g.add_argument("--closed", action="store_true")
    p.add_argument("--limit", type=int, default=500)
    p.set_defaults(fn=cmd_lots)
    p = sub.add_parser("summary")
    p.add_argument("--arm")
    p.add_argument("--live", action="store_true", help="the live ledger, marked at paper's recorded bids")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_summary)
    p = sub.add_parser("held", help="every open lot now, at the bid, and the room each arm has left")
    p.add_argument("--live", action="store_true", help="the live ledger, marked at paper's recorded bids")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_held)
    p = sub.add_parser("arms", help="each arm's rule, its levels now, what it waits for and what it has made")
    p.add_argument("--live", action="store_true", help="live's rule and limits, beside its paper twin")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_arms)
    p = sub.add_parser("sold", help="every sold lot, and each arm's sold and open lots together")
    p.add_argument("--from", dest="date_from", type=iso_date, help="the first day sold")
    p.add_argument("--to", dest="date_to", type=iso_date, help="the last day sold")
    p.add_argument("--fund")
    p.add_argument("--live", action="store_true", help="the live ledger, marked at paper's recorded bids")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_sold)
    p = sub.add_parser("sold-lot", help="the bids recorded while one sold lot was held")
    p.add_argument("--id", required=True, help="the lot's position_id")
    p.add_argument("--live", action="store_true", help="a lot of the live ledger, on paper's recorded bids")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_sold_lot)
    p = sub.add_parser("performance", help="each arm's path to its total, how far it fell, what it tied up")
    p.add_argument("--since", type=iso_date, help="count from this day, YYYY-MM-DD (default: the first)")
    p.add_argument("--live", action="store_true", help="the live ledger, beside its paper twin")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_performance)
    p = sub.add_parser("costs", help="what fees took, and whether paper fills like live")
    p.add_argument("--live", action="store_true", help="the live ledger, its fills beside the paper twin's")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_costs)
    p = sub.add_parser("changes", help="each arm against the one it changes a rule of, and rules changed")
    p.add_argument("--live", action="store_true", help="what live trades by, and what changed on its record")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_changes)

    p = sub.add_parser("guide", help="the rule as the settings have it, and one made-up week worked by it")
    p.set_defaults(fn=cmd_guide)
    p = sub.add_parser("shadow")
    p.add_argument("--arm", help="the paper arm to compare (default: live.arm)")
    p.add_argument("--since", type=iso_date, help="first day, YYYY-MM-DD")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_shadow)
    p = sub.add_parser("pair-compare")
    p.add_argument("--login", required=True, help="the paper pair, by account name")
    p.add_argument("--since", type=iso_date, help="first day, YYYY-MM-DD (never before start_date)")
    p.set_defaults(fn=cmd_pair_compare)
    p = sub.add_parser("day")
    p.add_argument("--date", type=iso_date, help="the session, YYYY-MM-DD (default: the latest with data)")
    p.add_argument("--live", action="store_true", help="the live ledger's session instead of paper's")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_day)
    p = sub.add_parser("decisions")
    p.add_argument("--date", type=iso_date, help="the session, YYYY-MM-DD (default: the latest with data)")
    p.add_argument("--live", action="store_true", help="the live ledger's session, and its skipped buys")
    p.add_argument("--live-db", dest="live_db", help="the live ledger (default: live_trades.db)")
    p.set_defaults(fn=cmd_decisions)
    for p in sub.choices.values():
        if any(x.dest == "live_db" for x in p._actions):
            p.add_argument(
                "--login",
                dest="account",
                help="with --live: a further real account of live_accounts, on its own ledger and block",
            )
    sub.add_parser("arm-settings").set_defaults(fn=cmd_arm_settings)
    p = sub.add_parser("backfill")
    p.add_argument("--arm", required=True)
    p.add_argument("--date", required=True, type=iso_date)
    p.add_argument("--replace", action="store_true", help="delete the arm's rows of that session first")
    p.add_argument("--dry-run", action="store_true", help="replay on a copy in memory; write nothing")
    p.set_defaults(fn=cmd_backfill)
    return ap


def main(argv=None) -> int:
    from cherrypick.ladder import live_account

    args = build_parser().parse_args(argv)
    account = getattr(args, "account", None)
    if account is None:
        return args.fn(args)
    try:
        if not getattr(args, "live", True):
            raise live_account.LiveAccountError("--login names a live ledger: add --live")
        live_account.activate(account)
        if live_account.on_paper():
            raise live_account.LiveAccountError(f"{account} is a paper pair: read it with pair-compare")
        return args.fn(args)
    except live_account.LiveAccountError as exc:
        return _print({"ok": False, "error": str(exc)})
    finally:
        live_account.activate(None)


if __name__ == "__main__":
    raise SystemExit(main())
