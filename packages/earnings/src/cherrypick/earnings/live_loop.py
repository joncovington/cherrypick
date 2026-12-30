"""The live earnings loop's commands: arm, disarm, status and one tick.

Live means iron condors only, one contract each, picked from the paper arm `filtered:iron_condor`. **This
version sends no order.** `live_tick` holds the broker adapter and asks the broker only for its own dry
run of each order, whatever `live.dry_run` says. This file imports nothing that trades (a source scan in
the tests holds that), so arming, disarming and reading the status never reach a broker.

    --arm --confirm YES   print DISCLAIMER.md; write the arm record on exactly YES, only while the three
                          config gates hold, a supervisor runs, it has a job for this loop and no halt
                          flag is up
    --disarm              remove the arm record
    --status              one JSON object: gates, arm, masked account, what is held; no broker call
    --once                one tick (`live_tick.run_once`)

The arm is for entries only: an open position is managed with or without it. It is for one day unless
`live.arm_persists` is a literal true when it is given. The tick removes a per-day record dated another
day before it reads anything, and removes today's at `live.disarm_at`. A standing arm keeps its record:
entries end at `live.disarm_at` and open again the next trading day, until a person disarms it.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import datetime

from cherrypick.core import home as _home
from cherrypick.core import killcriteria as _kill
from cherrypick.core import ledgers as _ledgers
from cherrypick.core import live as _live
from cherrypick.core import logs as _logs
from cherrypick.core import redact as _redact
from cherrypick.core.clock import ET, minute_of_day, now_et, now_iso

from cherrypick.earnings import cli as climod
from cherrypick.earnings import credentials, live_db, live_gates, paths

MODULE = "earnings"
ARMED_BY = "earnings-live-arm"
LEDGER_SCHEMA = "earnings"
NOTE = "this version sends no order: the tick asks the broker for a dry run of each order and journals it"

STANDING_NOTE = "the arm stands every trading day until a person disarms it (`--disarm`)"
PER_DAY_NOTE = "the arm is for today; tomorrow needs a fresh arm"

_logger = logging.getLogger("earnings_live_loop")


def log(message: str) -> None:
    _logs.configure(_logger, paths.log_path("earnings_live.log"))
    _logger.info(_redact.redact_accounts(message))


# --------------------------------------------------------------------------- the machine's state
def arm_date() -> str | None:
    return _live.arm_record_date(MODULE)


def arm_record() -> dict | None:
    return _live.read_arm_record(MODULE)


def suite_switch() -> bool | None:
    """`modules.earnings.enabled`, or None when the suite config could not be read."""
    return _live.suite_module_switch(MODULE)


def module_on() -> bool:
    """`modules.earnings.enabled` as a literal true: the text "false" is not a switch turned on."""
    return _live.suite_module_switch(MODULE) is True


def suite_job_declared() -> bool:
    """Whether the suite config gives this loop a supervisor job (`modules.earnings.live`). Without one
    nothing ticks, so an arm record would only sit there."""
    try:
        with open(_home.config_path(), encoding="utf-8") as f:
            block = json.load(f)["modules"][MODULE]["live"]
        return bool(block["task_name"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def gates_now(config: dict, *, designated: str | None = None, when=None) -> list[live_gates.Gate]:
    """Every gate against the machine's state right now. Reads files and the keyring, never a broker."""
    when = when or now_et()
    record = arm_record()
    return live_gates.evaluate(
        config,
        module_enabled=module_on(),
        armed_for=(record or {}).get("date"),
        standing=live_gates.standing_arm(config, record),
        went_live=live_gates.dry_run_went_live(config, record),
        today=when.date().isoformat(),
        now_min=minute_of_day(when),
        designated=designated if designated is not None else credentials.live_account(),
        halted=os.path.exists(_home.halt_flag_path()),
    )


# --------------------------------------------------------------------------- what is held
def book(today: str) -> dict:
    """What the live ledger holds, from the file alone. A ledger never written holds nothing. One that
    cannot be read is `unreadable` with its counts None: it cannot show that nothing is held."""
    path = live_db.ledger_path()
    empty = {"unreadable": None, "trades": [], "orders": [], "criticals": [], "records": []}
    if not os.path.exists(path):
        return empty
    try:
        conn = live_db.connect_ro(path)
        try:
            return {
                "unreadable": None,
                "trades": live_db.open_trades(conn),
                "orders": live_db.working_orders(conn),
                "criticals": live_db.decisions(conn, today, action="critical"),
                "records": _ledgers.READERS[LEDGER_SCHEMA](conn),
            }
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001 -- a readout must say "unknown", never break
        return {**empty, "unreadable": f"{type(exc).__name__}: {exc}"}


def _position(trade: dict) -> dict:
    return {k: trade.get(k) for k in ("order_id", "symbol", "expiration", "status", "needs_review")}


def status(config: dict, *, designated: str | None = None, when=None) -> dict:
    """One JSON readiness object. No broker call; the account is shown masked."""
    from cherrypick.earnings import live_tick

    when = when or now_et()
    today = when.date().isoformat()
    account = designated if designated is not None else credentials.live_account()
    gates = gates_now(config, designated=account, when=when)
    held = book(today)
    unknown = held["unreadable"] is not None
    kill = _kill.peek(MODULE, live_db.ARM, held["records"], live_gates.live_block(config).get("kill"))
    record = arm_record()
    armed_since = (record or {}).get("date")
    standing = live_gates.standing_arm(config, record)
    return {
        "ok": True,
        "module": MODULE,
        "today": today,
        "order_path": True,
        "dry_run": True,
        "note": NOTE,
        "ready": not live_gates.entry_blockers(gates),
        "unmet_gates": [g.name for g in live_gates.unmet(gates)],
        # The gates that leave a held position unmanaged. The rest of `unmet_gates` stop entries only,
        # and are unmet on every ordinary unarmed day.
        "manage_blockers": [g.name for g in live_gates.blockers(gates)],
        "gates": [g.as_dict() for g in gates],
        "armed_for": today if standing else armed_since,
        "armed_today": standing or armed_since == today,
        "armed_since": armed_since,
        "arm_persists": live_gates.arm_persists(config),
        "next_arm_stands": live_gates.next_arm_stands(config),
        "standing": standing,
        "standing_reason": live_gates.standing_reason(config, record),
        "account": _redact.mask_account(account) if account else None,
        "halt_flag": os.path.exists(_home.halt_flag_path()),
        "on_halt": dict(
            zip(("resting_entries", "problem"), live_gates.halt_resting_entries(config), strict=True)
        ),
        "kill": {"state": kill.get("state"), "reasons": kill.get("reasons") or []},
        "open_positions": None if unknown else len(held["trades"]),
        "positions": [_position(t) for t in held["trades"]],
        "working_orders": None if unknown else len(held["orders"]),
        "pending_entries": None if unknown else sum(o["side"] == "entry" for o in held["orders"]),
        "orphaned_orders": live_tick.read_orphans(),
        "broker_held": live_tick.read_hold(),
        "broker_health": live_tick.read_health(),
        # The watchdog's shape: an ISO time and a message.
        "criticals_today": [{"at": _iso(c["decided_at"]), "message": c["reason"]} for c in held["criticals"]],
        # A position is meant to be held for several sessions, so open is not settled, and it is overdue
        # only once its options have expired. `holds_overnight` tells the watchdog so.
        "holds_overnight": True,
        "session_settled": not unknown and not held["trades"] and not held["orders"],
        "overdue_settlement": [
            {"session": t["expiration"], "symbol": t["symbol"], "order_id": t["order_id"]}
            for t in held["trades"]
            if str(t["expiration"]) < today
        ],
        "ledger_unreadable": held["unreadable"],
    }


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(float(epoch), ET).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- arm and disarm
def arm(config: dict) -> dict:
    """Write the arm record, for today, or standing while `live.arm_persists` is a literal true (stamped
    `persists`, and `dry_run` true because this version sends nothing). Refuses, writing nothing, unless
    the three config gates hold and the supervisor has a job to tick this loop (`core.live.arm` adds: a
    supervisor running, no halt flag)."""
    gates = live_gates.config_gates(config, module_enabled=module_on())
    unmet = live_gates.unmet(gates)
    if unmet:
        return {
            "ok": False,
            "error": "gates unmet; nothing was armed: " + "; ".join(g.reason for g in unmet),
            "unmet_gates": [g.name for g in unmet],
        }
    if not suite_job_declared():
        return {
            "ok": False,
            "error": "no supervisor job runs this loop, so nothing would tick it or disarm it; nothing "
            "was armed. Copy the `live` block of modules.earnings from "
            "packages/orchestrator/config.example.json into your suite config",
        }
    problem = live_gates.halt_resting_entries(config)[1]
    if problem:
        return {"ok": False, "error": f"nothing was armed: {problem}", "unmet_gates": ["live.on_halt"]}
    persists = live_gates.next_arm_stands(config)
    out = _live.arm(
        MODULE,
        date=now_et().date().isoformat(),
        at=now_iso(),
        armed_by=ARMED_BY,
        stamp={"persists": True, "dry_run": True} if persists else None,
    )
    if out.get("ok"):
        out.update(
            order_path=True,
            dry_run=True,
            standing=persists,
            note=NOTE + "; " + (STANDING_NOTE if persists else PER_DAY_NOTE),
        )
    return out


def disarm(*, actor: str = "live-loop-disarm", reason: str | None = None) -> dict:
    return _live.disarm(MODULE, actor=actor, reason=reason)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="cherrypick-earnings live loop: arm, status and one tick")
    ap.add_argument("--config")
    ap.add_argument("--once", action="store_true", help="one tick; sends no order")
    ap.add_argument("--live", action="store_true", help="passed by a supervisor job; changes nothing")
    ap.add_argument("--status", action="store_true", help="one JSON readiness object")
    ap.add_argument("--arm", action="store_true", help="arm: prints DISCLAIMER.md")
    ap.add_argument("--confirm", help="with --arm: the word YES, exactly")
    ap.add_argument("--disarm", "--uninstall-task", dest="disarm", action="store_true", help="disarm now")
    args = ap.parse_args(argv)

    def out(payload) -> int:
        print(json.dumps(payload, indent=2, default=str))
        return 0 if payload.get("ok", True) else 1

    if args.disarm:
        return out(disarm())
    if not (args.arm or args.status or args.once):
        ap.error("choose one of --once, --status, --arm, --disarm")
    config = climod.load_config(args.config)
    if args.arm:
        return out(
            _live.arm_from_cli(
                MODULE, lambda: arm(config), confirm=args.confirm, prompted=True, require_enabled=False
            )
        )
    if args.status:
        return out(status(config))
    from cherrypick.earnings import live_tick

    return out(live_tick.run_once(config))


if __name__ == "__main__":
    raise SystemExit(main())
