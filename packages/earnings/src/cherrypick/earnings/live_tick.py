"""One tick of the live earnings loop: the only earnings module that opens the trading broker.

**This version sends no order.** Every order is built, priced and journaled as it would be sent, and
handed to the broker's own dry run (`dry_run_place`), which checks it and books nothing. The adapter
refuses a real submission whatever the caller passes and whatever `live.dry_run` says.

The tick, in order (`run_once`):

1. **The arm.** A per-day record dated another day, or past `live.disarm_at`, is removed before anything
   is read. A standing one (`live.arm_persists`) stays, and allows entries only until `live.disarm_at`;
   it is removed when a person switches the path off, or when `live.dry_run` goes false under it.
2. **Gates.** While a gate that blocks everything is unmet, nothing is read from the broker. A position
   held then is unmanaged, which is recorded as a critical.
3. **Flat and unarmed** ends here, with no broker call.
4. **Reconcile.** Our working orders at the broker (client id `ern.`) that the ledger does not hold; the
   broker's word on the orders it does; then the broker's positions against the open trades. Another
   module's order is never counted, cancelled or taken over. Anything unread or unmatched stops entries.
5. **Manage** every open position, armed or not, during market hours: mark, decide, close. The rules are
   paper's (`management.evaluate`, `management.execution_gate`), read from the live ledger's own events.
   A close once decided is worked on every later tick, one step a tick, until it fills.
6. **Enter**, armed with every gate held: at `live.select_at` read the paper scan once and keep the
   selection, then price each pick and ask the kill criteria. Nothing new at or after `live.entry_cutoff`,
   when working entries are due to be cancelled.

A dry run fills nothing, so it writes no order row and no trade: an intent lives in `live_decisions`.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime

from cherrypick.core import auth as _auth
from cherrypick.core import calendar as _cal
from cherrypick.core import db as _core_db
from cherrypick.core import execution as _execution
from cherrypick.core import jsonio as _jsonio
from cherrypick.core import killcriteria as _kill
from cherrypick.core import ledgers as _ledgers
from cherrypick.core import live as _live
from cherrypick.core import looplock
from cherrypick.core.clock import ET, minute_of_day, now_et, now_iso
from cherrypick.core.redact import mask_account

from cherrypick.earnings import (
    credentials,
    db_paper,
    dividends,
    filtered_arm,
    live_db,
    live_gates,
    live_loop,
    live_orders,
    live_select,
    management,
    paths,
    provider,
    scanner,
    session_clock,
)

MARKET_OPEN = 9 * 60 + 30
LOCK_STALE_SECONDS = 180
MODE = "dry_run"
SENDS_NOTHING = "this version of the earnings live path sends no order"

log = live_loop.log


# --------------------------------------------------------------------------- files beside the ledger
def _beside(name: str) -> str:
    return os.path.join(os.path.dirname(live_db.ledger_path()), name)


def hold_path() -> str:
    return _beside("live_held.json")


def orphans_path() -> str:
    return _beside("live_orphans.json")


def read_hold() -> dict:
    return _execution.read_hold(hold_path())


def read_orphans() -> list[dict]:
    return _execution.read_orphans(orphans_path())


def read_health() -> dict:
    return _execution.read_broker_health(_beside(_execution.HEALTH_FILENAME))


# --------------------------------------------------------------------------- the broker seam
class BrokerAdapter(_execution.Broker):
    """`core.execution.Broker` on the suite's designated account. Its live gate never opens."""

    def __init__(self):
        sessions = _auth.SessionManager(credentials.store)
        super().__init__(
            get_session=sessions.get_session,
            designated_account=credentials.live_account,
            live_gates=lambda: [SENDS_NOTHING],
            hold_path=hold_path(),
        )


def dry_run_place(broker, spec: dict) -> dict:
    """The broker's own check of an order: it validates and prices it, and books nothing."""
    return broker.place(spec, False)


# --------------------------------------------------------------------------- the tick's state
@dataclass
class Tick:
    config: dict
    conn: sqlite3.Connection
    broker: object
    when: datetime
    account: str | None
    cache_path: str | None
    paper_path: str
    stops: list[str] = field(default_factory=list)  # why nothing may be entered this tick
    orders_known: bool = True  # False while the broker's word on our orders is missing
    marks: int = 0
    intents: int = 0

    @property
    def day(self) -> str:
        return self.when.date().isoformat()

    @property
    def minute(self) -> int:
        return minute_of_day(self.when)

    def decide(self, action: str, *, once: bool = False, **fields) -> None:
        write = live_db.record_once if once else live_db.record_decision
        write(self.conn, session=self.day, mode=MODE, action=action, at=self.when.timestamp(), **fields)

    def stop(self, reason: str) -> None:
        if reason not in self.stops:
            self.stops.append(reason)

    def critical(self, message: str, *, symbol: str | None = None) -> None:
        """Something a person must look at: logged each tick, listed once a day in `--status`."""
        message = self.clean(message)
        log(f"CRITICAL {message}")
        self.decide("critical", once=True, symbol=symbol, reason=message)

    def clean(self, text) -> str:
        """`text` with the account number masked, wherever in a broker's message it stands."""
        text = str(text)
        return text.replace(self.account, mask_account(self.account)) if self.account else text


# --------------------------------------------------------------------------- reconcile
def ours(order: dict) -> bool:
    """Whether a broker order carries one of our client ids. Nothing else is evidence that it is ours."""
    return str(order.get("external_identifier") or "").startswith(live_orders.PREFIX + ".")


def sweep_orphans(t: Tick) -> int | None:
    """Our working orders at the broker that the ledger does not hold, or None when the broker could not
    be read: unknown is not none."""
    known = live_db.known_order_ids(t.conn)
    _execution.publish_known_orders(live_loop.MODULE, known, now_iso=now_iso())
    try:
        found = [o for o in _execution.orphans(t.broker, known) if ours(o)]
    except Exception as exc:  # noqa: BLE001 -- a failed sweep must not read as clean, nor stop the marks
        log(t.clean(f"orphan sweep failed ({type(exc).__name__}: {exc}); no order until it reads"))
        return None
    _jsonio.write_json_atomic(orphans_path(), {"at": now_iso(), "orphans": found})
    return len(found)


def _read_working_orders(t: Tick) -> None:
    """The broker's word on every order the ledger holds open."""
    for row in live_db.working_orders(t.conn):
        if row["broker_order_id"] is None:
            t.stop("order_without_broker_id")
            t.critical(f"order {row['client_id']} has no broker id: look for it at the broker")
            t.orders_known = False
            continue
        state = t.broker.status(row["broker_order_id"])
        if state.get("status") is None:
            t.stop("order_unreadable")
            t.orders_known = False
            continue
        word, _price = _execution.fill_state(state)
        if word == "filled":
            # Booking a fill belongs with sending orders. This version does neither.
            t.stop("fill_not_booked")
            t.critical(
                f"order {row['client_id']} filled at the broker and is not booked", symbol=row["symbol"]
            )
            t.orders_known = False
        elif word != "working":
            live_db.save_order(t.conn, {"client_id": row["client_id"], "state": word, "final": 1})


def _contract(symbol: str) -> str:
    return "".join(str(symbol or "").split())


def position_problems(trades: list[dict], positions: list[dict]) -> dict[str, str]:
    """The open trades the broker's positions do not cover: `{order_id: the first contract short}`.

    More of a contract than the ledger holds is somebody else's, and is left alone. Trades that share a
    contract must be covered together, so all of them are named when the broker holds too few."""
    held: dict[str, float] = {}
    for p in positions:
        held[_contract(p["symbol"])] = held.get(_contract(p["symbol"]), 0.0) + float(p["quantity"])
    want: dict[str, float] = {}
    for trade in trades:
        for leg in provider.legs_from_trade(trade):
            sign = -1 if leg.get("action") == "Sell to Open" else 1
            key = _contract(leg.get("symbol"))
            want[key] = want.get(key, 0.0) + sign * float(leg.get("quantity") or 1)
    short = {k for k, w in want.items() if (held.get(k, 0.0) - w) * (1 if w > 0 else -1) < 0}
    out = {}
    for trade in trades:
        legs = [_contract(leg.get("symbol")) for leg in provider.legs_from_trade(trade)]
        missing = [k for k in legs if k in short] if legs else ["no legs on file"]
        if missing:
            out[trade["order_id"]] = missing[0]
    return out


def reconcile(t: Tick) -> None:
    """The broker's truth against the ledger, before anything is decided (module docstring)."""
    orphans = sweep_orphans(t)
    if orphans is None:
        t.stop("orphan_sweep_unreadable")
        t.orders_known = False
    elif orphans:
        t.stop("orphaned_orders")
        t.critical(f"{orphans} working order(s) of ours at the broker are not in the ledger")
        t.orders_known = False
    if t.orders_known:
        _read_working_orders(t)
    trades = live_db.open_trades(t.conn)
    if not trades:
        return
    rows = t.broker.positions()
    if rows is None:
        t.stop("positions_unreadable")
        return
    for order_id, contract in position_problems(trades, rows).items():
        symbol = next(x["symbol"] for x in trades if x["order_id"] == order_id)
        live_db.save_trade(t.conn, {"order_id": order_id, "needs_review": f"position_mismatch: {contract}"})
        t.critical(f"{symbol}: the broker does not hold {contract} as the ledger does", symbol=symbol)
    if any(x["needs_review"] for x in live_db.open_trades(t.conn)):
        t.stop("position_needs_review")


# --------------------------------------------------------------------------- marks and exits
def quote(t: Tick, trade: dict) -> dict:
    """The position's legs priced from the stream cache, else from the broker's REST quotes."""
    policy = management.policy_for(live_select.STRATEGY, t.config)
    snap = provider.snapshot(
        trade,
        db_path=t.cache_path,
        max_quote_age_seconds=policy.get("quote_max_age_seconds"),
        max_spot_age_seconds=policy.get("spot_max_age_seconds"),
        now_ts=t.when.timestamp(),
    )
    if snap.get("ok") or snap.get("reason") in ("legs_expired", "no_legs_recorded"):
        return snap
    legs = provider.legs_from_trade(trade)
    quotes = broker_quotes(t, legs)
    try:
        live_orders.market(legs, quotes)
    except ValueError as exc:
        return {"ok": False, "reason": str(exc), "source": "rest"}
    return {
        "ok": True,
        "source": "rest",
        "quotes": quotes,
        "spot": None,
        "fresh": len(quotes),
        "stale": 0,
        "max_spread_pct": max((provider.spread_pct(q) or 0.0) for q in quotes.values()),
    }


def broker_quotes(t: Tick, legs: list[dict]) -> dict:
    """Each leg's quote straight from the broker, keyed as the legs name them. A leg it does not price is
    absent, which every caller refuses on."""
    found = t.broker.rest_quotes(options=[leg["symbol"] for leg in legs])["options"]
    return {leg["symbol"]: found[leg["symbol"]] for leg in legs if leg["symbol"] in found}


def mark(t: Tick, trade: dict, snap: dict) -> int:
    ok = bool(snap.get("ok"))
    spec = {
        "order_id": trade["order_id"],
        "session_date": t.day,
        "marked_at": t.when.timestamp(),
        "source": snap.get("source"),
        "usable": ok,
        "refusal": None if ok else snap.get("reason"),
        "quotes_fresh": snap.get("fresh"),
        "quotes_stale": snap.get("stale"),
        "max_leg_spread_pct": snap.get("max_spread_pct"),
        "spot": snap.get("spot"),
    }
    if ok:
        legs = provider.legs_from_trade(trade)
        debit = scanner.compute_generic_exit_debit(legs, snap["quotes"], scanner.exit_basis(trade))
        if debit is not None:
            spec.update(exit_debit=debit, unrealized_pnl=management.unrealized_pnl(trade, debit))
    t.marks += 1
    return live_db.save_mark(t.conn, spec)


def closing(t: Tick, order_id: str) -> dict | None:
    """The last close asked for this position, today or before: once decided, a close is worked until it
    fills, so a later tick whose own verdict is to hold still works it."""
    row = t.conn.execute(
        "SELECT session_date, detail_json FROM live_decisions WHERE action = 'close' AND trade_id = ? "
        "ORDER BY id DESC LIMIT 1",
        (order_id,),
    ).fetchone()
    return None if row is None else {"session": row["session_date"], **json.loads(row["detail_json"])}


def manage(t: Tick, trade: dict) -> None:
    """Mark one position, decide, and work its close."""
    snap = quote(t, trade)
    mark_id = mark(t, trade, snap)

    def event(action: str, reason: str, gate: str | None = None, detail: dict | None = None) -> None:
        live_db.save_event(
            t.conn,
            {
                "order_id": trade["order_id"],
                "occurred_at": t.when.timestamp(),
                "session_date": t.day,
                "phase": "management",
                "action": action,
                "reason": reason,
                "executed": False,
                "gate": gate,
                "detail": detail or {},
                "mark_id": mark_id,
            },
        )

    symbol = trade["symbol"]
    if snap.get("reason") == "legs_expired":
        live_db.save_trade(t.conn, {"order_id": trade["order_id"], "needs_review": "expired_while_open"})
        t.stop("position_needs_review")
        t.critical(
            f"{symbol}: still open after its options expired; the loop does not settle it", symbol=symbol
        )
        return event("hold", "legs_expired", "needs_review")
    if trade.get("needs_review"):
        return event("hold", "needs_review", "needs_review")
    if not snap.get("ok"):
        return event("hold", snap.get("reason") or "unpriceable", "unusable_mark")

    policy = management.policy_for(live_select.STRATEGY, t.config)
    events = live_db.events(t.conn, trade["order_id"], t.day)
    decision = management.evaluate(
        trade,
        snap,
        t.config,
        now=t.when,
        sessions_held=db_paper.session_span(trade.get("opened_at"), t.when.timestamp()),
        is_first_check_of_day=management.first_check_pending(events, policy, t.when),
        dividend_lookup=dividends.lookup_for(t.config),
    )
    last = closing(t, trade["order_id"])
    if not decision.closes and last is None:
        return event(decision.action, decision.reason, detail=decision.detail)

    urgent = bool(decision.detail.get("urgent"))
    reason = decision.reason if decision.closes else last["reason"]
    forced = reason in management.MUST_EXIT or urgent or bool(last and last["forced"])
    gate = management.execution_gate(
        snap, t.config, live_select.STRATEGY, now=t.when, reason=reason, urgent=urgent
    )
    if gate == "spread_too_wide" and (last or management.spread_patience_spent(events, policy, t.when)):
        gate = None
    if gate is None and not t.orders_known:
        gate = "orders_unknown"  # a close may already be working: a second one could open the reverse
    if gate:
        return event("close_all", reason, gate, decision.detail)
    ask = work_close(t, trade, reason=reason, forced=forced, last=last)
    return event("close_all", reason, ask, decision.detail)


def work_close(t: Tick, trade: dict, *, reason: str, forced: bool, last: dict | None) -> str:
    """Ask for the close at its next price, and say why it is not closed yet (the event's `gate`)."""
    legs = provider.legs_from_trade(trade)
    symbol = trade["symbol"]
    # A Day order ends with its session, so each day's walk starts again from that day's market.
    today = last if last and last["session"] == t.day else None
    step = today["step"] + 1 if today else 0
    try:
        market = live_orders.market(legs, broker_quotes(t, legs))
        price = live_orders.close_price(
            legs, **market, forced=forced, working=today["price"] if today else None
        )
        spec = live_orders.close_spec(legs, price=price, symbol=symbol, session=t.day, step=step)
    except ValueError as exc:
        log(f"{symbol}: close not priced ({exc})")
        return "close_not_priced"
    result = submit(t, spec)
    detail = {"reason": reason, "forced": forced, "step": step, "price": price, **market, **result}
    if not result["ok"]:
        t.critical(f"{symbol}: the broker's dry run refused the close: {result.get('error')}", symbol=symbol)
        return "close_refused"
    t.decide("close", symbol=symbol, trade_id=trade["order_id"], reason=reason, detail=detail)
    return MODE


def submit(t: Tick, spec: dict) -> dict:
    """The broker's dry run of `spec`, reduced to what is worth keeping and safe to store."""
    out = {"client_id": spec["external_identifier"], "ok": True, "validated": False}
    t.intents += 1
    if live_gates.live_block(t.config).get("validate_dry_run") is False:
        return out
    result = dry_run_place(t.broker, spec)
    kept = {k: result[k] for k in ("buying_power", "problems", "error") if result.get(k)}
    return {
        **out,
        "ok": bool(result.get("ok")),
        "validated": True,
        **json.loads(t.clean(json.dumps(kept, default=str))),
    }


# --------------------------------------------------------------------------- the paper scan
def read_paper(path: str, day: str) -> dict | None:
    """Tonight's paper rows, read-only and closed again before this returns. None when the paper scan
    has not run today, or its ledger is not there to read."""
    start = datetime.combine(date.fromisoformat(day), datetime.min.time(), tzinfo=ET).timestamp()
    try:
        conn = _core_db.connect_ro(path)
    except (OSError, sqlite3.Error):
        return None
    try:
        if not conn.execute("SELECT 1 FROM scan_log WHERE scan_date = ? LIMIT 1", (day,)).fetchone():
            return None
        trades = conn.execute(
            "SELECT * FROM trades WHERE arm = ? AND opened_at >= ?",
            (filtered_arm.tag(live_select.STRATEGY), start),
        ).fetchall()
        reviews = conn.execute(
            "SELECT symbol, scan_date, timing_assumed FROM entry_reviews WHERE scan_date = ?", (day,)
        ).fetchall()
        return {"trades": [dict(r) for r in trades], "reviews": [dict(r) for r in reviews]}
    except sqlite3.Error as exc:
        log(f"the paper ledger could not be read ({exc})")
        return None
    finally:
        conn.close()


def _block_list(config: dict) -> list[list[str]]:
    return config.get("correlation_block_list") or []


def held_now(t: Tick) -> list[live_select.Exposure]:
    """What counts against the caps: open positions, working entries, and today's dry-run entries, which
    would have been positions. ValueError when one of them has no worst case."""
    out = []
    for trade in live_db.open_trades(t.conn):
        loss = live_select.worst_case(live_orders.condor(trade["legs_json"]), trade["entry_credit"])
        out.append((trade["symbol"], loss))
    out += [(o["symbol"], o["worst_case"]) for o in live_db.working_orders(t.conn, "entry")]
    out += [
        (d["symbol"], d["detail"]["worst_case"]) for d in live_db.decisions(t.conn, t.day, action="entry")
    ]
    for symbol, loss in out:
        if not live_orders.finite(loss):
            raise ValueError(f"no worst case on file for {symbol}")
    return [live_select.Exposure(symbol, float(loss)) for symbol, loss in out]


def selection(t: Tick, paper: dict | None) -> dict | None:
    """This session's one selection: the kept one, or a new one from the paper scan."""
    kept = live_db.selection(t.conn, t.day)
    if kept is not None:
        return kept
    if paper is None:
        t.decide("no_selection", once=True, reason="paper_scan_missing")
        return None
    chosen = live_select.select(
        paper["trades"],
        paper["reviews"],
        t.day,
        limits=live_gates.limits(t.config),
        held=held_now(t),
        block_list=_block_list(t.config),
    )
    live_db.latch_selection(t.conn, t.day, chosen, at=t.when.timestamp())
    for c in chosen["selected"]:
        t.decide("selected", symbol=c["symbol"], twin_order_id=c["twin_order_id"], detail=c)
    for c in chosen["refused"]:
        t.decide(
            "refused", symbol=c["symbol"], twin_order_id=c["twin_order_id"], reason=c["reason"], detail=c
        )
    return live_db.selection(t.conn, t.day)


def note_late_twins(t: Tick, paper: dict | None) -> None:
    """Journal each paper condor opened after the selection was made: live does not trade it."""
    kept = live_db.selection(t.conn, t.day)
    if kept is None or paper is None:
        return
    seen = {c["twin_order_id"] for c in [*kept["selected"], *kept["refused"]]}
    for row in paper["trades"]:
        if live_select.is_candidate(row, t.day) and row["order_id"] not in seen:
            t.decide(
                "refused",
                once=True,
                symbol=row["symbol"],
                twin_order_id=row["order_id"],
                reason="after_selection",
            )


# --------------------------------------------------------------------------- entries
def past_cutoff(t: Tick) -> bool:
    end = live_gates.times(t.config)["entry_cutoff"]
    return end is None or t.minute >= end


def cancels_on_halt(t: Tick, gates: list[live_gates.Gate]) -> bool:
    """The halt is up and `live.on_halt` has it pull a resting entry."""
    halted = any(g.name == "halt.flag" and not g.ok for g in gates)
    return halted and live_gates.halt_resting_entries(t.config)[0] == _live.HALT_CANCEL


def cancel_entries(t: Tick, reason: str) -> None:
    """At the cutoff or under a halt, journal the cancel of each entry still working. This version sends
    no cancel."""
    for o in live_db.working_orders(t.conn, "entry"):
        t.decide(
            "cancel_entry",
            once=True,
            symbol=o["symbol"],
            twin_order_id=o["twin_order_id"],
            reason=reason,
            detail={"client_id": o["client_id"]},
        )


def kill_verdict(t: Tick) -> dict:
    """The kill criteria's answer for the next entry. A fresh block latches, so this is asked only here."""
    records = _ledgers.READERS[live_loop.LEDGER_SCHEMA](t.conn)
    return _kill.gate(live_loop.MODULE, live_db.ARM, records, live_gates.live_block(t.config).get("kill"))


def enter(t: Tick, pick: dict) -> None:
    """Price one pick on fresh quotes, check it again, and ask the broker's dry run for it."""
    symbol, twin = pick["symbol"], pick["twin_order_id"]

    def refuse(reason: str, detail: dict | None = None) -> None:
        t.decide("entry_refused", once=True, symbol=symbol, twin_order_id=twin, reason=reason, detail=detail)

    legs = pick["legs"]
    try:
        limits, held = live_gates.limits(t.config), held_now(t)
        market = live_orders.market(legs, broker_quotes(t, legs))
        spec = live_orders.entry_spec(
            legs, mid=market["mid"], floor=pick["floor"], symbol=symbol, session=t.day
        )
    except ValueError as exc:
        return refuse(str(exc).split(":")[0], {"message": str(exc)})
    over = live_select.cap_refusal(symbol, pick["worst_case"], held, limits, _block_list(t.config))
    if over:
        return refuse(over)
    kill = kill_verdict(t)
    if kill["state"] != _kill.NORMAL:
        return refuse("kill_criteria", {"reasons": kill["reasons"]})
    result = submit(t, spec)
    detail = {
        "price": spec["price"],
        "floor": pick["floor"],
        "twin_credit": pick["twin_credit"],
        "worst_case": pick["worst_case"],
        **market,
        **result,
    }
    if not result["ok"]:
        return refuse("broker_refused", detail)
    t.decide("entry", symbol=symbol, twin_order_id=twin, detail=detail)


def entries(t: Tick, gates: list[live_gates.Gate]) -> str:
    """Select once, then enter what was selected. Returns what stopped it, or `ok`."""
    at = live_gates.times(t.config)["select_at"]
    if live_gates.entry_blockers(gates):
        return "gates_unmet"
    if at is None or t.minute < at:
        return "before_select_at"
    paper = read_paper(t.paper_path, t.day)
    note_late_twins(t, paper)
    if past_cutoff(t):
        return "past_entry_cutoff"
    if t.stops:
        t.decide("no_entries", once=True, reason=t.stops[0])
        return t.stops[0]
    try:
        chosen = selection(t, paper)
    except ValueError as exc:
        t.critical(f"no selection: {exc}")
        return "exposure_unknown"
    if chosen is None:
        return "paper_scan_missing"
    done = {d["twin_order_id"] for d in live_db.decisions(t.conn, t.day, action="entry")}
    for pick in chosen["selected"]:
        if pick["twin_order_id"] not in done:
            enter(t, pick)
    return "ok"


# --------------------------------------------------------------------------- the tick
def holding(held: dict) -> bool:
    """Whether the ledger holds anything the loop must look after."""
    return bool(held["trades"] or held["orders"])


def _arm_holds(config: dict, *, day: str, now_min: int, out: dict) -> bool:
    """Whether the arm holds right now. Removes a record that no longer can, and says so in `out`."""
    record = live_loop.arm_record()
    if record is None:
        return False
    standing = live_gates.standing_arm(config, record)
    off = live_gates.switched_off(config, suite_switch=live_loop.suite_switch()) if standing else []
    problem = live_gates.arm_problem(
        config, armed_for=record.get("date"), today=day, now_min=now_min, standing=standing
    )
    if live_gates.dry_run_went_live(config, record):
        why, slug = "the standing arm was given in dry-run and live.dry_run is now false", "dry_run_went_live"
    elif off:
        why, slug = f"switched off ({', '.join(off)}), ending the standing arm", "switched_off"
    elif problem and not standing:
        why, slug = problem, _live.disarm_slug(problem)
    else:
        return problem is None  # past disarm_at a standing arm rests until the next trading day
    log(f"self-disarm: {why}")
    live_loop.disarm(actor="earnings-tick", reason=slug)
    out["disarmed"] = True
    return False


def run_once(
    config: dict,
    *,
    broker=None,
    broker_factory: Callable[[], object] | None = None,
    when: datetime | None = None,
    cache_path: str | None = None,
    paper_path: str | None = None,
    designated: str | None = None,
) -> dict:
    """One tick (module docstring). `broker` or `broker_factory` is the seam the tests use."""
    started = time.monotonic()
    when = (when or now_et()).astimezone(ET)
    day = when.date().isoformat()
    out: dict = {"ok": True, "date": day, "dry_run": True}
    if not _cal.is_trading_day(when.date()):
        return {**out, "skipped": "not_a_trading_day"}

    armed = _arm_holds(config, day=day, now_min=minute_of_day(when), out=out)
    out["armed_today"] = armed

    account = designated if designated is not None else credentials.live_account()
    gates = live_loop.gates_now(config, designated=account, when=when)
    held = live_loop.book(day)
    if held["unreadable"]:
        log(f"CRITICAL the live ledger cannot be read: {held['unreadable']}")
        return {**out, "ok": False, "skipped": "ledger_unreadable"}
    blocked = live_gates.blockers(gates)
    if blocked:
        out.update(skipped="gates_unmet", unmet_gates=[g.name for g in blocked])
        if holding(held):
            _unmanaged(when, len(held["trades"]), blocked)
        return out
    if not armed and not holding(held):
        return {**out, "skipped": "flat_and_unarmed"}

    lock = _beside("live_once.lock")
    os.makedirs(os.path.dirname(lock), exist_ok=True)
    if not looplock.acquire(lock, LOCK_STALE_SECONDS):
        return {**out, "skipped": "another_tick_is_running"}
    try:
        conn = live_db.connect()
        try:
            t = Tick(
                config=config,
                conn=conn,
                broker=broker if broker is not None else (broker_factory or BrokerAdapter)(),
                when=when,
                account=account,
                cache_path=cache_path,
                paper_path=paper_path or str(paths.paper_db_path()),
            )
            return {**out, **_tick(t, gates, started)}
        finally:
            conn.close()
    finally:
        looplock.release(lock)


def _unmanaged(when: datetime, positions: int, blocked: list[live_gates.Gate]) -> None:
    """Record that something is held and nobody is looking after it. The broker is not touched."""
    conn = live_db.connect()
    try:
        names = ", ".join(g.name for g in blocked)
        message = f"{positions} live position(s) are open and unmanaged: {names} not met"
        log(f"CRITICAL {message}")
        live_db.record_once(
            conn,
            session=when.date().isoformat(),
            mode=MODE,
            action="critical",
            reason=message,
            at=when.timestamp(),
        )
    finally:
        conn.close()


def _tick(t: Tick, gates: list[live_gates.Gate], started: float) -> dict:
    reconcile(t)
    trades = live_db.open_trades(t.conn)
    if MARKET_OPEN <= t.minute < session_clock.for_date(t.when.date()).close:
        for trade in trades:
            manage(t, trade)
    if past_cutoff(t):
        cancel_entries(t, "entry_cutoff")
    elif cancels_on_halt(t, gates):
        cancel_entries(t, "halted")
    entered = entries(t, gates)
    live_db.save_iteration(
        t.conn,
        {
            "ran_at": t.when.timestamp(),
            "session_date": t.day,
            "phase": MODE,
            "status": "ok",
            "open_positions": len(trades),
            "marks_written": t.marks,
            "actions_taken": t.intents,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "note": entered,
        },
    )
    return {
        "open_positions": len(trades),
        "marks_written": t.marks,
        "intents": t.intents,
        "entries": entered,
        "stops": t.stops,
    }
