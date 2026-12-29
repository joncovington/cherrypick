"""What a ladder paper pair (`live_accounts."alpaca.paper"`) does that the real account does not.

Its tick is the live loop's own (`live_tick.run_once`): the same planner, reconcile, caps and duplicate-order
protection. Around it a pair

- runs with no arm record. Its own `enabled`, attestation and limits still bind it, and the halt flag;
- keeps one ledger per `stage` (`live_account.STAGES`): `dry_run` sends nothing, `trial` sends and is read
  by no comparison, `on` counts from `start_date`. A stage left behind with a lot or an order keeps its
  sells working, and has its buys cancelled, until it is empty. The ladder has no stop and no time limit,
  so the next stage does not wait for that: shares do not net the way option legs do;
- is switched off for BUYS only (`BUYS_ONLY`). A lot held keeps its sell, and a missing one is placed.

This module decides nothing about an order and imports nothing that can send one. `check` reads one session
back and says whether the stage did what it should."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import date, datetime

from cherrypick.core import live as _live
from cherrypick.core.clock import ET, hhmm_to_min, minute_of_day, now_et

from cherrypick.ladder import live_account, live_db, live_gates, paper_loop, stream_request

#: Gates that stop the real account outright and only the buys of a pair.
BUYS_ONLY = frozenset({"live.enabled", "live.gate0_confirmed", "modules.ladder.enabled"})
TICK_GAP_MINUTES = 5


# --------------------------------------------------------------------------- gates
def gates(config: dict, *, designated: str | None = None, when: datetime | None = None) -> list:
    """`live_gates.evaluate` for a pair: no arm, `BUYS_ONLY`, and the pair's own gates after them."""
    from cherrypick.ladder import live_loop, live_tick

    when = when or now_et()
    live = live_gates.live_block(config)
    today = when.date().isoformat()
    account = designated if designated is not None else live_loop._designated()
    out = []
    for g in live_gates.evaluate(
        config,
        module_enabled=_live.suite_module_enabled(live_account.MODULE),
        armed_for=today,
        today=today,
        now_min=0,
        designated=account,
        halted=os.path.exists(live_loop.halt_flag_path()),
        arm_names=list(paper_loop.arms(config)),
        fund_names=list(stream_request.names(config)),
    ):
        if g.name == "arm.record":
            continue
        if g.name in BUYS_ONLY:
            g = replace(g, blocks="new_buys")
        if g.name == "account.designated" and not g.ok:
            g = replace(g, reason="no designated account: run `python -m cherrypick.core.alpaca designate`")
        out.append(g)

    def add(name: str, problem: str | None, fine: str, blocks: str = "new_buys") -> None:
        out.append(live_gates.Gate(name, problem is None, problem or fine, blocks))

    shared = live_account.shared_account_problem(config, live_account.name())
    add("pair.account", shared, "no other ladder pair trades this account", "all")
    stage, here = live.get("stage"), live_account.stage()
    left = None if here == stage else f"the stage is now {stage}: the {here} ledger only sells"
    add("pair.stage", left, f"the {stage} stage")
    add("pair.start_date", _start_problem(live, today), "the pair may trade")
    try:
        live_tick.fee_rates()
        add("pair.fees", None, "Alpaca's fee schedule reads")
    except Exception as exc:  # noqa: BLE001 -- whatever is wrong with a hand-written rate
        # A fill whose fee cannot be worked out has no net, so none is added to.
        add("pair.fees", f"broker.alpaca_fees: {exc}", "")
    return out


def _start_problem(live: dict, today: str) -> str | None:
    """Why `on` may not buy yet: it needs the first date that counts, and that date to have come."""
    if live.get("stage") != "on":
        return None
    try:
        first = date.fromisoformat(str(live.get("start_date"))).isoformat()
    except ValueError:
        return "start_date is missing: the `on` stage needs the first date that counts (YYYY-MM-DD)"
    return f"before start_date ({first})" if today < first else None


# --------------------------------------------------------------------------- stages
def holds(stage: str) -> bool:
    """Whether a stage's ledger has a lot or a working order. One that cannot be read counts as yes."""
    path = live_account.ledger_path(stage)
    if not os.path.exists(path):
        return False
    try:
        conn = live_db.connect_ro(path)
        try:
            return bool(live_db.open_lots(conn) or live_db.open_orders(conn))
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return True


def others_held() -> list[str]:
    return [s for s in live_account.STAGES if s != live_account.stage() and holds(s)]


# --------------------------------------------------------------------------- the tick
def _ticks_path() -> str:
    return os.path.join(live_account.data_dir(), "ticks.jsonl")


def _run(config: dict, kwargs: dict) -> dict:
    """One tick of the ledger in force, and the line `check` reads."""
    from cherrypick.ladder import live_tick

    when = kwargs["when"]
    out, error = {}, None
    try:
        out = live_tick.run_once(config, **kwargs)
        return out
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if out.get("skipped") != "not_a_trading_day":
            positions = out.get("positions") or {}
            line = {
                "at": when.isoformat(timespec="seconds"),
                "date": when.date().isoformat(),
                "error": error,
                "skipped": out.get("skipped"),
                "unmet": out.get("unmet_gates"),
                "orphans": out.get("orphans"),
                "planned": out.get("planned"),
                "positions_readable": positions.get("readable"),
                "positions_differ": sorted(
                    f for f, r in (positions.get("funds") or {}).items() if r["broker"] != r["ledger"]
                ),
            }
            os.makedirs(live_account.data_dir(), exist_ok=True)
            with open(_ticks_path(), "a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")


def tick(config: dict, **kwargs) -> dict:
    """One minute of the pair: each stage left holding something, then the stage in force. `config` is
    `live_account.config_view`, and the stage in force is already chosen."""
    kwargs["when"] = (kwargs.get("when") or now_et()).astimezone(ET)
    stage = live_account.stage()
    left = {}
    try:
        for other in others_held():
            live_account.use_stage(other)
            left[other] = _run(config, dict(kwargs))
        live_account.use_stage(stage)
        if live_gates.live_block(config).get("enabled") is not True and not holds(stage):
            return {"ok": True, "stage": stage, "idle": "enabled is not true", "left_behind": left}
        return {**_run(config, dict(kwargs)), "stage": stage, "left_behind": left}
    finally:
        live_account.use_stage(stage)


# --------------------------------------------------------------------------- status and check
def status(config: dict) -> dict:
    """What a pair's `--status` says in place of an arm."""
    live = live_gates.live_block(config)
    return {
        "account_name": live_account.name(),
        "stage": live_account.stage(),
        "start_date": live.get("start_date"),
        "arm_exempt": True,
        "mode": "paper",
        "note": "simulated orders at Alpaca: no arm is needed and no money moves"
        if live_account.sends()
        else "the dry_run stage: it reads the account and builds each order, and sends none",
        "other_stages_held": others_held(),
    }


def _ticks() -> list[dict]:
    try:
        with open(_ticks_path(), encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except OSError:
        return []


def check(config: dict, *, when: datetime | None = None) -> dict:
    """Did the stage do what it should in its latest session? Reads files only."""
    when = (when or now_et()).astimezone(ET)
    live, stage = live_gates.live_block(config), live_account.stage()
    fails: list[dict] = []

    def fail(name: str, detail=None) -> None:
        fails.append({"fail": name, **({"detail": detail} if detail else {})})

    out = {"ok": True, "account_name": live_account.name(), "stage": stage}
    ticks = _ticks()
    if not ticks:
        fail("no_session")
        return {**out, "pass": False, "fails": fails}
    day = ticks[-1]["date"]
    ticks = [t for t in ticks if t["date"] == day]
    _check_ticks(ticks, live, day, when, fail)
    conn = live_db.connect_ro(live_db.live_db_path())
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM ladder_decisions WHERE trade_date = ?", (day,))]
        latched = {
            r[0]
            for r in conn.execute("SELECT symbol FROM ladder_reference_latches WHERE session = ?", (day,))
        }
        funds = {str(s).upper() for s in live.get("symbols") or []}
        if funds - latched:
            fail("no_reference_close", sorted(funds - latched))
        if live_account.sends():
            _check_sent(conn, rows, live, day, when, fail)
        else:
            _check_built(conn, rows, fail)
        start = str(live.get("start_date") or "")
        early = [
            o["client_id"] for o in live_db.orders(conn, side="buy") if (o["placed_session"] or day) < start
        ]
        if stage == "on" and early:
            fail("before_start_date", early)
        seen = _seen(conn)
    finally:
        conn.close()
    keys = ("at", "error", "skipped", "unmet")
    bad = [{k: t[k] for k in keys if t.get(k)} for t in ticks if not _good(t)]
    return {
        **out,
        "session": day,
        "pass": not fails,
        "fails": fails,
        "ticks": len(ticks),
        "ticks_failed": [
            {k: t[k] for k in ("at", "error", "skipped", "unmet") if t.get(k)} for t in bad[-5:]
        ],
        "blocked": sorted({f"{r['symbol']}: {r['reason']}" for r in rows if r["mode"] == "blocked"}),
        "seen_so_far": seen,
        "other_stages_held": others_held(),
    }


def _hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _good(t: dict) -> bool:
    return not t.get("error") and not t.get("skipped")


def _check_ticks(ticks: list[dict], live: dict, day: str, when: datetime, fail) -> None:
    """The session was covered by ticks that worked, none more than `TICK_GAP_MINUTES` after the last."""
    start, end = hhmm_to_min(live.get("session_start"), 495), hhmm_to_min(live.get("disarm_at"), 1200)
    if when.date().isoformat() == day and minute_of_day(when) <= end:
        fail("window_not_over")
        end = minute_of_day(when)
    minutes = [minute_of_day(datetime.fromisoformat(t["at"])) for t in ticks if _good(t)]
    marks = [start, *(m for m in minutes if start <= m <= end), end]
    gaps = [(a, b) for a, b in zip(marks, marks[1:], strict=False) if b - a > TICK_GAP_MINUTES]
    if gaps:
        fail(
            "window_not_covered", [f"{a // 60:02d}:{a % 60:02d}-{b // 60:02d}:{b % 60:02d}" for a, b in gaps]
        )
    if ticks[-1].get("orphans"):
        fail("unknown_order", ticks[-1]["orphans"])
    planned = [t for t in ticks if t.get("planned")]
    if planned and planned[-1]["positions_readable"] is False:
        fail("positions_unreadable")
    elif planned and planned[-1]["positions_differ"]:
        fail("positions_differ", planned[-1]["positions_differ"])


def _check_built(conn, rows: list[dict], fail) -> None:
    """`dry_run`: every order the plan wanted was built, and none was sent."""
    planned = [r for r in rows if r["mode"] in ("dry_run", "sell_check") and " place " in f" {r['reason']} "]
    checks = [r for r in rows if r["mode"] == "sell_check"]
    if not planned:
        fail("nothing_planned")
    wrong = [
        r["reason"]
        for r in [*planned, *checks]
        if not ((json.loads(r["detail"] or "{}") or {}).get("validation") or {}).get("ok")
    ]
    if wrong:
        fail("not_built", sorted(set(wrong)))
    sent = [o["client_id"] for o in live_db.orders(conn)]
    if sent:
        fail("order_sent", sent)


def _check_sent(conn, rows: list[dict], live: dict, day: str, when: datetime, fail) -> None:
    """`trial` and `on`: Alpaca took every order, and what should rest does."""
    from cherrypick.ladder import live_tick

    refused = [r for r in rows if r["mode"] == "refused" and r["reason"].startswith("place ")]
    if refused:
        why = [f"{r['reason']}: {(json.loads(r['detail'] or '{}') or {}).get('error')}" for r in refused]
        fail("rejected", why)
    working = live_db.open_orders(conn)
    selling = {o["lot_id"]: o for o in working if o["side"] == "sell"}
    for lot in live_db.open_lots(conn):
        if lot["exit_reason"] == live_tick.REVIEW_MARK:
            fail("partial_sell", lot["position_id"])
            continue
        order = selling.get(lot["position_id"])
        if order is None or order["shares"] != lot["quantity"]:
            fail("no_sell_resting", lot["position_id"])
    over = when.date().isoformat() > day or minute_of_day(when) > hhmm_to_min(live.get("disarm_at"), 1200)
    left = [o["client_id"] for o in working if o["side"] == "buy"]
    if over and left:
        fail("buy_left_resting", left)


def _seen(conn) -> dict:
    """What this stage has met so far, over all its sessions. None of it is a failure when it is 0."""
    filled = [o for o in live_db.orders(conn) if o["filled_shares"]]

    def outside(o: dict) -> bool:
        minute = minute_of_day(datetime.fromisoformat(o["filled_at"]))
        return not 9 * 60 + 30 <= minute < 16 * 60

    return {
        "buy_fills": sum(o["side"] == "buy" for o in filled),
        "sell_fills": sum(o["side"] == "sell" for o in filled),
        "outside_regular_hours": sum(map(outside, filled)),
        "part_fills": sum(o["filled_shares"] < o["shares"] for o in filled),
    }
