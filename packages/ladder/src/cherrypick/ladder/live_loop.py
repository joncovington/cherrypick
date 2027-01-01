"""The ladder's live loop commands (issue #1337): arm, disarm, status and one tick.

The order path exists and ships in dry-run: `live_tick` holds the broker adapter, the reconcile and the
tick, and is the only ladder module that imports anything that trades. This file imports nothing that
does (a source scan in the tests holds that), so arming, disarming and reading the status never reach a
broker.

    --arm --confirm YES   print DISCLAIMER.md; write the arm record on exactly YES, only while
                          live.enabled, live.gate0_confirmed and modules.ladder.enabled hold
    --install-task        the same arm without the prompt (/live-ladder-start calls it after its YES)
    --disarm              stop buying now; the next tick cancels the resting buys and ends the arm
    --status              one JSON object: every gate, the masked account, armed today and whether
                          the arm stands, dry-run or live, anything held after an uncertain submit;
                          no broker call
    --login NAME          an account of `live_accounts` (`live_account`): another broker login's real
                          account, for every command but --check, or a paper pair, for --once, --status
                          or --check
    --check               a paper pair's latest session: pass, or what failed (`paper_pair.check`)
    --once                one tick (`live_tick.run_once`): gates, orphan sweep, reconcile, then plan
                          and apply while armed. Sends nothing while `live.dry_run` is true

The arm is per day unless `live.arm_persists` is a literal true when it is given.

- **Per-day:** the record is good for its date only, and `live.disarm_at` (ET) ends the day. The tick
  removes a record dated another day before it reads anything, and at `disarm_at` it cancels the
  resting buys while the arm is still valid, then disarms itself.
- **Standing** (`live_gates.standing_arm`): the record is stamped `persists` and the arm holds every
  trading day until a person disarms it. Each `disarm_at` still cancels the session's resting buys and
  places none until the next `session_start`; the record stays. The tick ends a standing arm itself
  when a person switches off `live.enabled`, the attestation or the module (`live_gates.switched_off`;
  a read that fails only blocks the tick), or when it was given in dry-run and `live.dry_run` is
  now false, so real orders always follow a fresh YES.

**A disarm cancels what rests.** `--disarm` marks the record `disarming` rather than removing it, because
the tick that would cancel a resting buy, or record one that fills, runs only while the record is there.
The mark blocks every new buy at once. The tick (`live_tick`) cancels the resting buys whatever
`live.on_halt` says, and removes the record when the broker shows none left.
"""

from __future__ import annotations

import argparse
import json
import logging
import os

from cherrypick.core import calendar as _cal
from cherrypick.core import home as _home
from cherrypick.core import live as _live
from cherrypick.core import logs as _logs
from cherrypick.core import redact as _redact
from cherrypick.core.clock import hhmm_to_min, minute_of_day, now_et, now_iso

from cherrypick.ladder import cli as climod
from cherrypick.ladder import live_account, live_db, live_gates, other_accounts, paper_loop, stream_request

MODULE = "ladder"
ARMED_BY = "live-ladder-start"
DRY_RUN_NOTE = (
    "the order path ships in dry-run: the tick reads the broker and journals the orders it would send, "
    "and sends none until live.dry_run is set to false by hand"
)
LIVE_NOTE = "live.dry_run is false: with every gate held, the tick places and cancels real orders"

_logger = logging.getLogger("ladder_live_loop")


def log_file():
    return _home.logs_dir("ladder") / live_account.log_name()


def _log(message: str) -> None:
    _logs.configure(_logger, log_file())
    _logger.info(_redact.redact_accounts(message))


def halt_flag_path() -> str:
    return str(_home.halt_flag_path())


def arm_record_path() -> str:
    return str(_live.arm_record_path(live_account.arm_key()))


def arm_stamp_date() -> str | None:
    return _live.arm_record_date(live_account.arm_key())


def arm_record() -> dict | None:
    return _live.read_arm_record(live_account.arm_key())


def suite_switch() -> bool | None:
    return _live.suite_module_switch(MODULE)


STANDING_NOTE = "the arm stands every trading day until a person disarms it (`--disarm`)"
PER_DAY_NOTE = "the arm is for today; tomorrow needs a fresh arm"


def _designated() -> str | None:
    if live_account.on_paper():
        from cherrypick.ladder import live_tick

        return live_tick.paper_designated()
    from cherrypick.ladder import credentials

    return credentials.own_account()


def gates_now(config: dict, *, designated: str | None = None, when=None) -> list[live_gates.Gate]:
    """Every gate against the machine's state right now. Reads files and the keyring, never a broker."""
    when = when or now_et()
    if live_account.arm_exempt():
        from cherrypick.ladder import paper_pair

        return paper_pair.gates(config, designated=designated, when=when)
    record = arm_record()
    account = designated if designated is not None else _designated()
    gates = live_gates.evaluate(
        config,
        module_enabled=_live.suite_module_enabled(MODULE),
        armed_for=(record or {}).get("date"),
        standing=live_gates.standing_arm(config, record),
        went_live=live_gates.dry_run_went_live(config, record),
        disarming=_live.disarming(record) is not None,
        today=when.date().isoformat(),
        now_min=minute_of_day(when),
        designated=account,
        halted=os.path.exists(halt_flag_path()),
        arm_names=list(paper_loop.arms(config)),
        fund_names=list(stream_request.names(config)),
        login=live_account.login(),
    )
    if live_account.login() is not None:
        gates += live_gates.login_gates(same_account=live_account.same_account_problem(config, account))
    return gates


def book_counts() -> tuple[int | None, int | None]:
    """(open lots, working orders) the live ledger holds, from the file alone. A ledger that was never
    written, or one with no lot or order table yet, holds none; one that cannot be read is
    (None, None), because it cannot show that nothing is held. The orchestrator reads these before
    it changes the designated account."""
    path = live_db.live_db_path()
    if not os.path.exists(path):
        return 0, 0
    try:
        conn = live_db.connect_ro(path)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            lots = len(live_db.open_lots(conn)) if "ladder_positions" in tables else 0
            orders = len(live_db.open_orders(conn)) if "ladder_orders" in tables else 0
            return lots, orders
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 -- a status note must say "unknown", never break the status
        return None, None


def resting_buys() -> int | None:
    """How many buys the live ledger holds open at the broker, from the file alone; None when it cannot
    be read, which is never taken as none."""
    path = live_db.live_db_path()
    if not os.path.exists(path):
        return 0
    try:
        conn = live_db.connect_ro(path)
        try:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'ladder_orders'").fetchone():
                return 0
            return sum(1 for r in live_db.open_orders(conn) if r["side"] == "buy")
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 -- an unreadable ledger is unknown, never empty
        return None


def traded_symbols() -> set[str]:
    """Every symbol the live ledger has traded, from the file alone. None are known from one that is not
    there or does not read."""
    path = live_db.live_db_path()
    if not os.path.exists(path):
        return set()
    try:
        conn = live_db.connect_ro(path)
        try:
            return live_db.traded_symbols(conn)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 -- unknown covers nothing
        return set()


def _disarm_status(record: dict | None) -> dict | None:
    """The disarm under way, for `--status`: since when, why, and the buys still resting."""
    mark = _live.disarming(record)
    if mark is None:
        return None
    return {"at": mark.get("at"), "reason": mark.get("reason"), "resting_buys": resting_buys()}


def status(config: dict, *, designated: str | None = None, when=None) -> dict:
    """One JSON readiness object. No broker call; the account is shown masked."""
    when = when or now_et()
    account = designated if designated is not None else _designated()
    gates = gates_now(config, designated=account, when=when)
    today = when.date().isoformat()
    from cherrypick.ladder import live_tick

    dry = live_tick.dry_run(config)
    open_lots, working_orders = book_counts()
    exempt = live_account.arm_exempt()
    record = None if exempt else arm_record()
    armed_since = (record or {}).get("date")
    standing = live_gates.standing_arm(config, record)
    out = {
        "ok": True,
        "open_lots": open_lots,
        "working_orders": working_orders,
        "orphaned_orders": len(live_tick.read_orphans()),
        "module": MODULE,
        "order_path": True,
        "dry_run": dry,
        "mode": "dry-run" if dry else "live",
        "note": DRY_RUN_NOTE if dry else LIVE_NOTE,
        "held": live_tick.read_held(),
        "checks": live_tick.read_checks(),
        "today": today,
        "armed_today": standing or armed_since == today,
        "armed_for": today if standing else armed_since,
        "armed_since": armed_since,
        "arm_persists": live_gates.arm_persists(config),
        "standing": standing,
        "standing_reason": live_gates.standing_reason(config, record),
        "arm_symbols": live_gates.arm_symbols(config, record, traded_symbols()) if record else None,
        "disarming": _disarm_status(record),
        "account": _redact.mask_account(account) if account else None,
        "halt_flag": os.path.exists(halt_flag_path()),
        "on_halt": dict(
            zip(("resting_entries", "problem"), live_gates.halt_resting_entries(config), strict=True)
        ),
        "ready": live_gates.ready(gates),
        "new_buys_allowed": live_gates.new_buys_allowed(gates),
        "unmet_gates": [g.name for g in live_gates.unmet(gates)],
        "gates": [g.as_dict() for g in gates],
    }
    if not exempt:
        out["overlap"] = other_accounts.shared(config)
    if exempt:
        from cherrypick.ladder import paper_pair

        out = {k: v for k, v in out.items() if k not in ARM_KEYS} | paper_pair.status(config)
    return out


#: What `--status` says of an arm, which a paper pair does not have.
ARM_KEYS = frozenset(
    {
        "armed_today",
        "armed_for",
        "armed_since",
        "arm_persists",
        "arm_symbols",
        "standing",
        "standing_reason",
        "disarming",
    }
)


def install_task(config: dict | None = None) -> dict:
    """Arm: the arm record and nothing else, for today, or standing while `live.arm_persists` is a
    literal true (the record is stamped `persists` and the `dry_run` it was given under). Either is
    stamped with the symbols it covers, those whose ladder is on: one added later, or off now and switched on
    later, buys nothing until the next arm. Refuses, writing
    nothing, unless the three config gates hold and `live.on_halt` reads. Under a live supervisor only
    (`cherrypick.core.live.arm`)."""
    config = config if config is not None else climod.load_config()
    unmet = live_gates.config_unmet(config, module_enabled=_live.suite_module_enabled(MODULE))
    if unmet:
        return {
            "ok": False,
            "error": "config gates unmet; nothing was armed: "
            + "; ".join(f"{g.name}: {g.reason}" for g in unmet),
            "unmet_gates": [g.name for g in unmet],
        }
    problem = live_gates.halt_resting_entries(config)[1]
    if problem:
        return {"ok": False, "error": f"nothing was armed: {problem}", "unmet_gates": ["live.on_halt"]}
    from cherrypick.ladder import live_tick

    dry = live_tick.dry_run(config)
    persists = live_gates.arm_persists(config)
    before = live_gates.arm_symbols(config, arm_record(), traded_symbols())
    stamp: dict = {"symbols": live_gates.on_symbols(config)}
    if persists:
        stamp |= {"persists": True, "dry_run": dry}
    out = _live.arm(
        live_account.arm_key(), date=now_et().date().isoformat(), at=now_iso(), armed_by=ARMED_BY, stamp=stamp
    )
    if out.get("ok"):
        out["order_path"] = True
        out["dry_run"] = dry
        out["standing"] = persists
        out["symbols"] = before
        out["overlap"] = other_accounts.notes(config)
        out["note"] = (
            (DRY_RUN_NOTE if dry else LIVE_NOTE) + "; " + (STANDING_NOTE if persists else PER_DAY_NOTE)
        )
    return out


DISARM_ACTOR = "live-loop-disarm"
LAST_TICK_MINUTES = 30  # the supervisor's `disarm_grace_minutes`: ticks go on this long past `disarm_at`


def uninstall_task(*, actor: str = DISARM_ACTOR, reason: str | None = None) -> dict:
    """Remove the arm record. The arm journal (`core.live.arm_events`) records who did it:
    `live-loop-disarm` is the command, the tick names itself (`ladder-tick`) and says why."""
    return _live.disarm(live_account.arm_key(), actor=actor, reason=reason)


def finish_disarm() -> bool:
    """Remove a record that is still marked `disarming`, journaled as whoever asked for it. A record armed
    again since the mark has none, so it is left alone."""
    mark = _live.disarming(arm_record())
    if mark is None:
        return False
    return bool(uninstall_task(actor=mark.get("actor") or DISARM_ACTOR, reason=mark.get("reason")).get("ok"))


def _tick_will_come(config: dict, record: dict, when) -> bool:
    """Whether the supervisor will run a tick on this record that can finish a disarm. No job is derived
    for a module switched off, or for a per-day record of another day or past its last tick."""
    if suite_switch() is False:
        return False
    if record.get("persists") is True:
        return True
    last = live_gates.disarm_minute(config) + LAST_TICK_MINUTES
    return record.get("date") == when.date().isoformat() and minute_of_day(when) < last


def _buying_hours(config: dict, when) -> bool:
    live = live_gates.live_block(config)
    start = hhmm_to_min(live.get("session_start") or live_gates.DEFAULT_SESSION_START, 8 * 60 + 15)
    if not _cal.is_trading_day(when.date()):
        return False
    return start <= minute_of_day(when) < live_gates.disarm_minute(config)


def disarm(config: dict | None, *, when=None) -> dict:
    """`--disarm`: stop buying now, and end the arm once no ladder buy rests at the broker.

    This never reaches the broker. It marks the record (`core.live.mark_disarming`), which blocks every
    new buy at once, and the next tick cancels what rests, rests the sell of a buy that filled on the
    way out, and removes the record. The record is removed here instead when nothing can be resting
    (dry-run, or outside buying hours with no buy in the ledger) or no tick will come to finish it.
    `config` None is a config that could not be read: the mark is still right, since it only stops buys."""
    from cherrypick.ladder import live_tick

    when = when or now_et()
    record = arm_record()
    if record is None:
        return uninstall_task()
    left = resting_buys()
    dry = config is not None and live_tick.dry_run(config)
    idle = config is not None and left == 0 and not _buying_hours(config, when)
    coming = _tick_will_come(config or {}, record, when)
    marked = False
    if coming and not dry and not idle:
        marked = _live.mark_disarming(live_account.arm_key(), at=when.isoformat(), actor=DISARM_ACTOR)
    if not marked:
        out = uninstall_task()
        if left != 0:
            out["warning"] = (
                f"{'an unknown number of' if left is None else left} ladder buy(s) may still rest at the "
                "broker and nothing will cancel them: check it"
            )
            out["detail"] += "; " + out["warning"]
        return out
    detail = (
        f"disarming: no new buys; {'?' if left is None else left} resting buy(s) to cancel, then the arm ends"
    )
    if not _cal.is_trading_day(when.date()):
        detail += "; no tick runs until the next trading day"
    if not _live.supervisor_heartbeat_fresh():
        detail += (
            "; the supervisor is not running, so nothing cancels them until it is back: check the broker"
        )
    return {
        "ok": True,
        "arm_record_removed": False,
        "disarming": True,
        "resting_buys": left,
        "detail": detail,
    }


def run_once(config: dict, **kwargs) -> dict:
    """One tick: `live_tick.run_once`. The broker adapter is built there, after the gates pass."""
    from cherrypick.ladder import live_tick

    return live_tick.run_once(config, **kwargs)


def _config_for(args) -> dict:
    """The config of the account the command names: `live` is that account's own block, so no command for
    a further one can read the main one's switches."""
    config = climod.load_config(args.config)
    return live_account.config_view(config, args.login) if args.login else config


def _pair_command(args) -> dict:
    """A command for a paper pair. It has no arm, so nothing here arms or disarms."""
    from cherrypick.ladder import paper_pair

    if args.arm or args.install_task or args.disarm:
        return {"ok": False, "error": f"{live_account.name()} runs with no arm; its `enabled` switches it"}
    try:
        config = _config_for(args)
    except live_account.LiveAccountError as exc:
        return {"ok": False, "error": str(exc)}
    live_account.use_stage(config["live"]["stage"])
    if args.status:
        return status(config)
    if args.check:
        return paper_pair.check(config)
    if args.once:
        return paper_pair.tick(config)
    return {"ok": False, "error": "choose one of --once, --status, --check"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="cherrypick-ladder live loop: arm, status and one tick")
    ap.add_argument("--config")
    ap.add_argument("--login", metavar="NAME", help="an account in live_accounts (alpaca.paper, margin)")
    ap.add_argument("--once", action="store_true", help="one tick; sends nothing while live.dry_run is true")
    ap.add_argument("--status", action="store_true", help="one JSON readiness object")
    ap.add_argument("--check", action="store_true", help="with --login: did the pair's latest session pass")
    ap.add_argument(
        "--arm",
        action="store_true",
        help="arm for today, or standing while live.arm_persists is true: prints DISCLAIMER.md, "
        "needs --confirm YES",
    )
    ap.add_argument("--confirm", help="with --arm: the word YES, exactly")
    ap.add_argument(
        "--install-task",
        action="store_true",
        help="the same arm, the agent path (/live-ladder-start calls it after its own YES)",
    )
    ap.add_argument(
        "--disarm",
        "--uninstall-task",
        dest="disarm",
        action="store_true",
        help="stop buying now, cancel the resting buys on the next tick, then end the arm",
    )
    args = ap.parse_args(argv)

    def out(payload) -> int:
        print(json.dumps(payload, indent=2, default=str))
        return 0 if payload.get("ok", True) else 1

    try:
        live_account.activate(args.login)
    except live_account.LiveAccountError as exc:
        return out({"ok": False, "error": str(exc)})
    if live_account.on_paper():
        return out(_pair_command(args))
    if args.check:
        return out({"ok": False, "error": "--check reads a paper pair's session: name it with --login"})
    if args.disarm:
        try:
            config = _config_for(args)
        except Exception:  # noqa: BLE001 -- a config that does not read must never stop a disarm
            config = None
        return out(disarm(config))
    try:
        config = _config_for(args)
    except live_account.LiveAccountError as exc:
        return out({"ok": False, "error": str(exc)})
    if args.arm or args.install_task:
        return out(
            _live.arm_from_cli(
                MODULE,
                lambda: install_task(config),
                confirm=args.confirm,
                prompted=args.arm,
                require_enabled=True,
            )
        )
    if args.status:
        return out(status(config))
    if args.once:
        return out(run_once(config))
    ap.error("choose one of --once, --status, --arm, --install-task, --disarm")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
