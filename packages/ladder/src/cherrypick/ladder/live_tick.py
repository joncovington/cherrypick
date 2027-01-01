"""The ladder's live tick (issue #1337, part 3): the one module that touches the broker.

`live_loop` holds the commands (arm, disarm, status, once) and imports nothing that trades; this module
holds the broker adapter, the reconcile and the tick, and a source scan in the tests keeps trading
imports out of every other ladder file. The adapter is built inside `run_once`, never at import.

**The tick, in this order** (`run_once`):

  0. the dead-man's switch: an arm record dated another day is removed before any broker read
  1. gates: every gate that blocks everything (all but `arm.record`) must hold, or nothing is read
     (but for the cancel pass below, when a person switched live off)
  2. orphan sweep: working orders at the broker carrying one of our client ids (`ldr.`) that the
     ledger has never heard of. Other modules' orders in the same account are not ours and are never
     counted. Detection and adoption only: the reconcile records them by their client id
  3. **reconcile**, before any plan: read the broker's word on every order the ledger holds open (and
     adopt ours the ledger lacks), turn filled buys into lots and filled sells into closed lots with
     realized money, then refine fees from the broker's transaction rows. A fill the ledger has not
     seen yet cannot reach `plan`, so a resting buy that already filled is never cancelled and
     re-placed. A read that fails leaves the tick without a plan (`reconcile_incomplete`)
  4. **splits** (before the reconcile, ledger only): each `live.splits` entry gone ex since a lot was
     bought restates that lot once (`apply_splits`), so the planner prices the new terms
  5. **positions cross-check**, after the reconcile and before the plan (`check_positions`): the broker's
     equity shares per fund against the ledger's open live shares (`live_checks`). A shortfall, a
     suspected split or an unreadable read stops that fund's (or every fund's) new buys and leaves
     the resting sells alone
  6. plan inputs, `orders.plan`, `orders.Executor`

**A part-filled buy** still working has its fills recorded on its order row and no lot yet. Once
`PART_FILL_WAIT_SECONDS` have passed since the tick that first saw them, the plan cancels the rest; the
order then ends, the reconcile makes the smaller lot, and its sell is placed.

**Unarmed**, and before `session_start`, the tick stops after the reconcile: it reads, it places and
cancels nothing. **At `disarm_at`** the tick still runs once more while the arm is valid: the planner
cancels every resting buy (and never a sell), a second reconcile-and-plan pass catches a buy that
filled as it was cancelled and rests its sell, and only then does the loop disarm itself.

**A disarm under way** (the record is marked `disarming`, by `--disarm` or by the tick when a person
switched a gate off) runs that same pass at once: no new buy, every resting buy cancelled, a late fill's
sell placed. The record goes when the broker and the ledger both show no buy left (`_settle_disarm`);
until then every tick tries again, and after `DISARM_SLOW_MINUTES` it says so. **With a gate off** the
pass cancels buys and records fills and places nothing (`_cancel_only`), so a buy that filled has no sell
and is alerted (`lot_without_sell`).

**Dry-run is the default** (`live.dry_run`): the Executor logs what it would send into the decisions
journal (`mode = dry_run`) and the broker is read, never written. A real submission needs
`live.dry_run: false` and every gate, re-checked by the adapter on each placement.

**A paper pair** (`live_account`, `paper_pair`) runs this same tick on its own ledger, against Alpaca. It
has no arm record and never touches the real account's; whether it sends follows the stage of the ledger
(`live_account.sends`); its order ids are used once and carry the stage; a part-filled order that ended is
read by its fills; its fees are Alpaca's published ones; and no new sell goes out for a fund whose shares
at Alpaca are fewer than the pair's ledgers hold.

**A further real account** (`live_accounts.<login>`) runs this same tick, armed by its own record, on its own
ledger and credentials, for its own symbols inside its own caps: no tick reads another account. It spends its
own cash and never borrows, and on margin it places no new sell for a fund whose shares at the broker are
fewer than its ledger holds.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from datetime import date, datetime
from functools import partial

from cherrypick.core import alpaca as _alpaca
from cherrypick.core import auth as _auth
from cherrypick.core import broker as _broker
from cherrypick.core import calendar as _cal
from cherrypick.core import execution as _execution
from cherrypick.core import fees as _fees
from cherrypick.core import home as _home
from cherrypick.core import live as _live
from cherrypick.core import logs as _logs
from cherrypick.core import looplock
from cherrypick.core import redact as _redact
from cherrypick.core.alpaca import fees as _alpaca_fees
from cherrypick.core.clock import ET, hhmm_to_min, minute_of_day, now_et, now_iso
from cherrypick.core.live import cash as _cash

from cherrypick.ladder import analytics as _analytics
from cherrypick.ladder import (
    live_account,
    live_checks,
    live_db,
    live_gates,
    live_loop,
    orders,
    paper_loop,
    provider,
    rules,
)

_logger = logging.getLogger("ladder_live_tick")

FEE_LOOKBACK_DAYS = 5  # a modeled fee is refined from the broker's rows for this long after the fill
FEE_READS_PER_TICK = 3
PAPER_FEES = "modeled_alpaca"
DISARM_SLOW_MINUTES = 5  # a disarm still waiting on a resting buy after this long is an alert
PART_FILL_WAIT_SECONDS = 120  # a part-filled buy's rest is cancelled this long after it is first seen
CANCEL_REQUESTED = "cancel requested"  # the saved state of an order whose cancel is pending at the broker
REVIEW_MARK = "partial_sell_review"  # an open lot's exit_reason while a person looks at a partly sold lot


def log_file():
    return _home.logs_dir("ladder") / live_account.log_name()


def _log(message: str) -> None:
    _logs.configure(_logger, log_file())
    _logger.info(_redact.redact_accounts(message))


def hold_path() -> str:
    """Where an uncertain submit's hold lives, so it outlasts the one-minute process that made it."""
    return os.path.join(live_account.account_dir(), "live_held.json")


def orphans_path() -> str:
    return os.path.join(live_account.data_dir(), "live_orphans.json")


def once_lock_path() -> str:
    return os.path.join(live_account.account_dir(), "live_once.lock")


def checks_path() -> str:
    """The last tick's splits, positions cross-check and dry-run intents, for `--status` (no broker)."""
    return os.path.join(live_account.data_dir(), "live_checks.json")


def read_checks() -> dict:
    try:
        with open(checks_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_checks(state: dict) -> None:
    try:
        os.makedirs(live_account.data_dir(), exist_ok=True)
        tmp = checks_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, default=str)
        os.replace(tmp, checks_path())
    except OSError:
        pass  # a status note must never break a tick


def dry_run(config: dict) -> bool:
    """Whether the loop sends nothing. True unless `live.dry_run` is exactly `false`: a missing key, a
    string or a null all stay dry. A paper pair's follows its ledger's stage."""
    if live_account.on_paper():
        return not live_account.sends()
    return live_gates.live_block(config).get("dry_run") is not False


def read_held() -> dict:
    """What a persisted hold refuses, from the file alone (no broker): for `--status`."""
    return _execution.read_hold(hold_path())


def read_orphans() -> list[dict]:
    return _execution.read_orphans(orphans_path())


# --------------------------------------------------------------------------- the broker seam
class _Gated:
    """What stands in front of either adapter's placements.

    Every live placement re-reads the gates, so a gate flipped mid-tick (the arm record removed, the
    designation cleared, the halt flag set) bites on the next order. Gates that block everything stop
    a sell too; the halt flag stops an order that opens a position (a buy) and nothing else. Real
    submission also needs `live.dry_run: false`: the adapter refuses while it is true, whatever the
    caller passed."""

    _config: dict
    gate_when: datetime | None = None  # the clock the gates are read at; the tick pins it at disarm_at

    def _gates(self):
        return live_loop.gates_now(self._config, when=self.gate_when or now_et())

    def _unmet_for_all(self) -> list[str]:
        unmet = [f"{g.name}: {g.reason}" for g in self._gates() if not g.ok and g.blocks == "all"]
        if dry_run(self._config):
            stage = live_account.stage()
            unmet.append(
                f"the {stage} stage sends no order"
                if stage
                else "live.dry_run: true -- the loop sends nothing"
            )
        return unmet

    def place(self, spec: dict, live: bool) -> dict:
        if live and _broker.opens_position(spec):
            blocked = [f"{g.name}: {g.reason}" for g in self._gates() if not g.ok and g.blocks == "new_buys"]
            if blocked:
                return {"ok": False, "error": "live submission gated", "unmet_gates": blocked}
        return super().place(spec, live)


class BrokerAdapter(_Gated, _execution.Broker):
    """`cherrypick.core.execution.Broker` with the ladder's credentials, designated account and live
    gates injected, and a hold that outlives the process."""

    def __init__(self, config: dict):
        from cherrypick.ladder import credentials

        self._config = config
        sessions = _auth.SessionManager(credentials.session_store())
        super().__init__(
            get_session=sessions.get_session,
            designated_account=lambda: live_loop._designated(),
            live_gates=self._unmet_for_all,
            hold_path=hold_path(),
        )


class PaperAdapter(_Gated, _alpaca.AlpacaBroker):
    """The same over Alpaca's paper account, for a paper pair."""

    def __init__(self, config: dict):
        self._config = config
        super().__init__(live_gates=self._unmet_for_all, hold_path=hold_path())


NOT_DESIGNATED = "no designated account: run `python -m cherrypick.core.alpaca designate`"


def paper_designated() -> str | None:
    """The Alpaca paper account `python -m cherrypick.core.alpaca designate` stored."""
    return _alpaca.designated_account()


def fee_rates() -> dict:
    """Alpaca's published fees with the suite config's `broker.alpaca_fees` over them; raises on a rate it
    does not know."""
    broker = live_account.suite_config().get("broker")
    return _alpaca_fees.schedule((broker or {}).get("alpaca_fees") if isinstance(broker, dict) else None)


def make_broker(config: dict):
    """The adapter of the account this process trades. Which one is the account's to say, never a config
    key's: the real account can only be tastytrade's."""
    return (PaperAdapter if live_account.on_paper() else BrokerAdapter)(config)


# --------------------------------------------------------------------------- the journal
def _journal(conn, *, day: str, arm: str, symbol: str, mode: str, reason: str, accepted: bool, detail=None):
    live_db.record_decision(
        conn,
        trade_date=day,
        arm=arm,
        symbol=symbol or "-",
        mode=mode,
        reason=_redact.redact_accounts(reason),
        accepted=accepted,
        detail=_redact.redact_accounts(json.dumps(detail, default=str)) if detail is not None else None,
    )


# --------------------------------------------------------------------------- orphans
def _every_ledger(conn, read: Callable) -> list:
    """`read` of this ledger, and for a paper pair of its other stages' too: they share one account."""
    out = list(read(conn))
    if live_account.on_paper():
        for which in live_account.STAGES:
            path = live_account.ledger_path(which)
            if which != live_account.stage() and os.path.exists(path):
                other = live_db.connect_ro(path)
                try:
                    out += read(other)
                finally:
                    other.close()
    return out


def own_order(eid: str) -> bool:
    """Whether an order found at the broker with no ledger row belongs in THIS ledger: always on the real
    account, and on a paper pair only when it carries this stage's mark. `dry_run` sent none."""
    if not live_account.on_paper():
        return True
    return live_account.sends() and orders.tagged(eid, live_account.id_tag())


def sweep_orphans(conn, broker, log=_log) -> int | None:
    """Working orders carrying one of our client ids that the ledger has never recorded, or None when
    the broker could not be read (unknown is not zero). Other modules' orders in the account have other
    client ids (or none) and are not counted. Also publishes our order ids for the other loops' sweeps."""
    known = _every_ledger(conn, live_db.known_order_ids)
    _execution.publish_known_orders(live_account.live_key(), known, now_iso=now_iso())
    try:
        found = _execution.orphans(broker, known)
    except Exception as exc:  # noqa: BLE001 -- a failed sweep must not break the tick, and must not read as clean
        log(f"orphan sweep failed ({type(exc).__name__}: {exc}); will retry next tick")
        return None
    found = [o for o in found if str(o.get("external_identifier") or "").startswith(orders.PREFIX + ".")]
    try:
        os.makedirs(live_account.data_dir(), exist_ok=True)
        with open(orphans_path(), "w", encoding="utf-8") as f:
            json.dump({"at": now_iso(), "orphans": found}, f)
    except OSError:
        pass
    if found:
        log(
            f"ORPHANED LADDER ORDERS at the broker, unknown to the ledger: "
            f"{[o.get('order_id') for o in found]}; "
            "adopting them by client id in the reconcile"
        )
    return len(found)


# --------------------------------------------------------------------------- reconcile
def _fills(status: dict) -> tuple[int, float | None, str | None]:
    """(shares filled, their average price, latest fill time) from an order status row's fills."""
    qty, cash, latest = 0.0, 0.0, None
    for f in status.get("fills") or []:
        try:
            q, p = abs(float(f["quantity"])), float(f["fill_price"])
        except (KeyError, TypeError, ValueError):
            continue
        qty += q
        cash += q * p
        at = f.get("filled_at")
        if at and (latest is None or str(at) > latest):
            latest = str(at)
    if qty <= 0:
        return 0, None, latest
    return int(round(qty)), cash / qty, latest


def _et_date(stamp: str | None, fallback: datetime) -> date:
    try:
        return datetime.fromisoformat(str(stamp)).astimezone(ET).date()
    except (TypeError, ValueError):
        return fallback.astimezone(ET).date()


def _lot_key(position_id: str) -> str:
    return orders._slug(position_id)


def _adopt(conn, o: dict, parsed: dict, account: str | None, day: str) -> dict:
    row = {
        "client_id": str(o["external_identifier"]),
        "order_id": str(o["order_id"]),
        "side": parsed["side"],
        "symbol": parsed.get("symbol") or "",
        "lot_id": None,
        "shares": parsed["shares"],
        "limit_price": parsed["price"],
        "account": account,
        "state": str(o.get("status") or "working").strip().lower(),
        "final": 0,
        "placed_at": now_iso(),
        "placed_session": day,
        "adopted": 1,
    }
    if parsed["side"] == "sell":
        lots = {_lot_key(lot["position_id"]): lot for lot in live_db.open_lots(conn)}
        match = lots.get(parsed["lot"])
        if match:
            row["lot_id"], row["symbol"] = match["position_id"], match["symbol"]
        else:
            row["symbol"] = str(o.get("underlying_symbol") or "")
    live_db.save_order(conn, row)
    return row


def _lot_from_buy(conn, row: dict, rule: dict, arm: str, qty: int, avg: float, at: datetime) -> dict | None:
    parsed = orders.parse_id(row["client_id"])
    if parsed is None or parsed["side"] != "buy":
        return None
    session = orders.buy_session(parsed)
    position_id = orders.buy_lot_id(arm, parsed)
    if live_db.lot(conn, position_id) is not None:
        return None
    fee, source = _modeled_fee(qty, avg, "buy")
    tgt = orders.sell_target({"cost": avg, "shares": qty}, rule, 0)
    lot = {
        "position_id": position_id,
        "arm": arm,
        "symbol": parsed["symbol"],
        "entry_rule": rule["entry"],
        "target_rule": rule["target"],
        "quantity": qty,
        "buy_level": parsed["price"],
        "buy_price": round(avg, 4),
        "buy_session": session,
        "buy_time": at.astimezone(ET).isoformat(timespec="seconds"),
        "status": "open",
        "target_price": tgt,
        "target_stage": "gain",
        "entry_value": round(-qty * avg, 2),
        "account": row.get("account"),
        "buy_order_id": row["order_id"],
        "buy_client_id": row["client_id"],
        "buy_fees": fee,
        "fees_source": source,
    }
    live_db.save_position(conn, lot)
    return lot


def _modeled_fee(qty: int, price: float, side: str) -> tuple[float | None, str | None]:
    """A fill's fee until a better figure is known, and where it came from. A paper pair's is None here:
    Alpaca rounds a day's sums and not a fill's, so `_charge_schedule` works them out a day at a time."""
    if live_account.on_paper():
        return None, None
    return _fees.stock_trade_fee(qty, price, side=side, ndigits=4), "modeled"


def _close_lot(conn, row: dict, lot: dict, rule: dict, qty: int, avg: float, at: datetime) -> dict:
    sell_session = at.astimezone(ET).date()
    age = rules.age_days(date.fromisoformat(lot["buy_session"]), sell_session)
    stage = rules.target_stage(rule["target"], age)
    sell_fee, source = _modeled_fee(qty, avg, "sell")
    update = {
        "position_id": lot["position_id"],
        "status": "closed",
        "sell_price": round(avg, 4),
        "sell_session": sell_session.isoformat(),
        "sell_time": at.astimezone(ET).isoformat(timespec="seconds"),
        "exit_reason": f"target_{stage}",
        "target_stage": stage,
        "hold_days": age,
        "sell_order_id": row["order_id"],
        "sell_client_id": row["client_id"],
        "sell_fees": sell_fee,
        "fees_source": source,
        **_money(lot, qty, avg, lot.get("buy_fees"), sell_fee),
    }
    if sell_fee is None:  # a paper pair's, until `_charge_schedule`: no net before its fee is known
        update.update(fees=None, net_pnl=None, net_pct=None)
    live_db.save_position(conn, update)
    return update


def _money(lot: dict, qty: int, sell_price: float, buy_fees, sell_fees) -> dict:
    """A closed lot's money: signed cash flow, whole-position dollars, rows that add up."""
    entry = float(lot["entry_value"])
    exit_value = round(qty * sell_price, 2)
    gross = round(entry + exit_value, 2)
    fees = round(float(buy_fees or 0.0) + float(sell_fees or 0.0), 2)
    net = round(gross - fees, 2)
    return {
        "exit_value": exit_value,
        "gross_pnl": gross,
        "fees": fees,
        "settlement": 0.0,
        "slippage": 0.0,
        "net_pnl": net,
        "net_pct": round(100.0 * net / -entry, 4) if entry else None,
    }


def _moved(status: dict, row: dict) -> bool:
    """Whether a working order's limit is no longer the one it was placed at."""
    try:
        return abs(float(status["price"]) - float(row["limit_price"])) >= 0.005
    except (KeyError, TypeError, ValueError):
        return False


def _note_part_fill(conn, row: dict, status: dict, when: datetime, log) -> None:
    """Record what a working buy has filled so far. No lot: the order can still fill, and a lot is made
    once, when it ends. `part_filled_at` is this ledger's first sight of the fill and never moves: no
    broker is known to give a first fill's time while the order works."""
    qty, avg, latest = _fills(status)
    if not qty or qty == row.get("filled_shares"):
        return
    seen_at = when.astimezone(ET).isoformat(timespec="seconds")
    at = datetime.fromisoformat(latest).astimezone(ET).isoformat(timespec="seconds") if latest else seen_at
    update = {
        "client_id": row["client_id"],
        "filled_shares": qty,
        "fill_price": round(avg, 4),
        "filled_at": at,
        "part_filled_at": row.get("part_filled_at") or seen_at,
    }
    live_db.save_order(conn, update)
    log(f"buy {row['client_id']} part-filled: {qty} of {row['shares']}")


def _apply_status(
    conn, row: dict, status: dict, rule: dict, arm: str, when: datetime, out: dict, log
) -> None:
    """Fold one order's broker status into the ledger. Idempotent: a final order is never touched again."""
    state, price = _execution.fill_state(status, fallback_price=row["limit_price"])
    if live_account.on_paper():
        if status.get("partial"):  # Alpaca's word for an order that is over and filled only in part
            state = "partial"
        elif state == "working" and _moved(status, row):
            alert = {"kind": "limit_changed_by_broker", "order": row["client_id"], "limit": status["price"]}
            out["alerts"].append(alert)
    day = when.astimezone(ET).date().isoformat()
    if state == "working":
        text = str(status.get("status") or "").strip().lower()
        if live_account.on_paper() and status.get("broker_status") == "pending_cancel":
            text = CANCEL_REQUESTED
        if text and text != row["state"]:
            live_db.save_order(conn, {"client_id": row["client_id"], "state": text})
        if row["side"] == "buy":
            _note_part_fill(conn, row, status, when, log)
        return
    qty, avg, latest = _fills(status)
    source = "fills"
    if state == "filled" and qty == 0:  # filled, but the broker itemised nothing: the order's own price
        qty, avg, source = int(row["shares"]), price, "order_price"
    at = datetime.fromisoformat(latest) if latest else when
    update = {
        "client_id": row["client_id"],
        "state": state,
        "final": 1,
        "filled_shares": qty or None,
        "fill_price": round(avg, 4) if avg else None,
        "filled_at": at.astimezone(ET).isoformat(timespec="seconds") if qty else None,
        "fill_source": source if qty else None,
        "ended_session": None if qty else day,
    }
    if qty:
        update["fees"], update["fees_source"] = _modeled_fee(qty, avg, row["side"])
    live_db.save_order(conn, update)
    row = {**row, **update}
    if not qty:
        log(f"order {row['client_id']} ended {state}, unfilled")
        return
    if row["side"] == "buy":
        lot = _lot_from_buy(conn, row, rule, arm, qty, avg, at)
        if lot:
            out["new_lots"].append(lot["position_id"])
            if state != "filled" and qty < int(row["shares"]):
                out["alerts"].append({"kind": "partial_buy", "lot": lot["position_id"], "filled": qty})
            log(f"buy filled: {lot['symbol']} {qty} at {avg:.4f} (lot {lot['position_id']})")
        return
    parsed = orders.parse_id(row["client_id"]) or {}
    lot = next((x for x in live_db.open_lots(conn) if _lot_key(x["position_id"]) == parsed.get("lot")), None)
    if lot is None:
        out["alerts"].append({"kind": "sell_filled_for_no_open_lot", "order": row["client_id"]})
        return
    if qty < int(lot["quantity"]):
        # Shares were sold and the order ended. The lot's cost no longer matches its shares, so it
        # waits for a person: it stays open, and no further sell is planned for it (REVIEW_MARK).
        live_db.save_position(conn, {"position_id": lot["position_id"], "exit_reason": REVIEW_MARK})
        out["alerts"].append({"kind": "partial_sell", "lot": lot["position_id"], "sold": qty})
        log(f"PARTIAL SELL on {lot['position_id']}: {qty} of {lot['quantity']}; left open for a person")
        return
    live_db.save_order(conn, {"client_id": row["client_id"], "lot_id": lot["position_id"]})
    closed = _close_lot(conn, row, lot, rule, qty, avg, at)
    out["closed_lots"].append(lot["position_id"])
    word = "gross" if closed["net_pnl"] is None else "net"
    money = closed[f"{word}_pnl"]
    log(f"sold {lot['symbol']} {qty} at {avg:.4f} (lot {lot['position_id']}), {word} {money:.2f}")


def _refine_fees(conn, broker, when: datetime, log) -> int:
    """Replace a filled order's modeled fee with the broker's own transaction rows, when they are
    readable and carry the order. Never invents a fee: a read that fails or finds nothing leaves the
    model in place for the next tick."""
    today = when.astimezone(ET).date()
    pending = [
        r
        for r in live_db.orders(conn)
        if r["final"] and r["state"] == "filled" and r.get("fees_source") == "modeled" and r.get("filled_at")
    ]
    by_day: dict[str, list[dict]] = {}
    for r in pending:
        d = _et_date(r["filled_at"], when)
        if 0 <= (today - d).days <= FEE_LOOKBACK_DAYS:
            by_day.setdefault(d.isoformat(), []).append(r)
    refined = 0
    for d in sorted(by_day)[:FEE_READS_PER_TICK]:
        transactions, error = broker.history(d)
        if transactions is None:
            log(f"fee read for {d} failed ({error}); the modeled fees stand")
            continue
        for r in by_day[d]:
            rows = [
                t
                for t in transactions
                if t.get("transaction_type") == "Trade" and str(t.get("order_id")) == str(r["order_id"])
            ]
            if not rows:
                continue
            fee = round(sum(_fees.broker_fee_total(t) for t in rows), 4)
            live_db.save_order(conn, {"client_id": r["client_id"], "fees": fee, "fees_source": "broker"})
            _refresh_lot_fees(conn, r, fee)
            refined += 1
    return refined


def _charge_schedule(conn, log) -> int:
    """Alpaca's published fee on every fill of a paper pair, which charges none itself. Alpaca adds each
    kind of fee up over an account's day and rounds that sum, so a day's fills are charged in the order
    they filled and come to the day's total. A day is worked again whenever a fill joins it."""
    filled = [r for r in live_db.orders(conn) if r["final"] and r.get("filled_shares") and r.get("filled_at")]
    due = {r["filled_at"][:10] for r in filled if r.get("fees") is None}
    if not due:
        return 0
    try:
        rates = fee_rates()
    except Exception as exc:  # noqa: BLE001 -- no fee is better than a wrong one; the gate names it
        log(f"fees not recorded, retried next tick: {type(exc).__name__}: {exc}")
        return 0
    done = 0
    for day in sorted(due):
        fills, before = [], 0.0
        for r in sorted(
            (r for r in filled if r["filled_at"][:10] == day), key=lambda r: (r["filled_at"], r["id"])
        ):
            fills.append({"symbol": r["symbol"], "action": r["side"], "quantity": r["filled_shares"],
                          "fill_price": r["fill_price"]})  # fmt: skip
            total = _alpaca_fees.day_fees(fills, rates=rates)["total"]
            fee, before = round(total - before, 2), total
            if r.get("fees") != fee:
                live_db.save_order(
                    conn, {"client_id": r["client_id"], "fees": fee, "fees_source": PAPER_FEES}
                )
                _refresh_lot_fees(conn, r, fee)
                done += 1
    return done


def _refresh_lot_fees(conn, order_row: dict, fee: float) -> None:
    column = "buy_fees" if order_row["side"] == "buy" else "sell_fees"
    id_column = "buy_order_id" if order_row["side"] == "buy" else "sell_order_id"
    r = conn.execute(
        f"SELECT * FROM ladder_positions WHERE {id_column} = ?", (order_row["order_id"],)
    ).fetchone()
    if r is None:
        return
    lot = {**dict(r), column: fee}
    update = {"position_id": lot["position_id"], column: fee}
    if lot["status"] == "closed":
        update.update(
            _money(lot, int(lot["quantity"]), float(lot["sell_price"]), lot["buy_fees"], lot["sell_fees"])
        )
    both = [o for o in (lot.get("buy_order_id"), lot.get("sell_order_id")) if o is not None]
    sources = [(live_db.order_by_broker_id(conn, o) or {}).get("fees_source") for o in both]
    if live_account.on_paper():
        update["fees_source"] = PAPER_FEES
    else:
        update["fees_source"] = "broker" if sources and all(s == "broker" for s in sources) else "modeled"
    live_db.save_position(conn, update)


def reconcile(conn, broker, config: dict, *, when: datetime, account: str | None, log=_log) -> dict:
    """Bring the ledger up to the broker's word. Read only toward the broker."""
    live = live_gates.live_block(config)
    arm = str(live.get("arm") or "").strip()
    rule = orders.arm_rule(config)
    out: dict = {
        "complete": True,
        "new_lots": [],
        "closed_lots": [],
        "adopted": [],
        "alerts": [],
        "unreadable": [],
    }
    if rule is None:
        return {**out, "complete": False, "error": f"live.arm {arm!r} is not an enabled paper arm"}
    day = when.astimezone(ET).date().isoformat()
    try:
        seen = {
            str(o["order_id"]): o
            for o in [*broker.orders_today(), *broker.working_orders()]
            if o.get("order_id") is not None
        }
    except Exception as exc:  # noqa: BLE001
        log(f"reconcile could not read the broker's orders ({type(exc).__name__}: {exc})")
        return {**out, "complete": False, "error": f"{type(exc).__name__}: {exc}"}
    for o in seen.values():
        eid = str(o.get("external_identifier") or "")
        parsed = orders.parse_id(eid)
        if parsed is None or live_db.order(conn, eid) is not None or not own_order(eid):
            continue
        _adopt(conn, o, parsed, account, day)
        out["adopted"].append(eid)
        log(f"adopted {eid} (order {o['order_id']}) found at the broker with no ledger row")
    for row in live_db.open_orders(conn):
        if not row.get("order_id"):
            continue
        status = broker.status(row["order_id"])
        if status.get("status") is None:
            out["complete"] = False
            out["unreadable"].append(row["client_id"])
            log(f"no status for {row['client_id']}: {status.get('error') or 'the broker gave none'}")
            continue
        _apply_status(conn, row, status, rule, arm, when, out, log)
    if out["unreadable"]:
        log(f"reconcile incomplete: no status for {out['unreadable']}")
    else:
        paper = live_account.on_paper()
        out["fees_refined"] = _charge_schedule(conn, log) if paper else _refine_fees(conn, broker, when, log)
    return out


# --------------------------------------------------------------------------- splits
def restate_lot(lot: dict, split: live_checks.Split) -> dict:
    """The lot's columns at the split's terms. Shares and cost go through the planner's own `restate`,
    so the ledger and the plan agree on how a reverse split rounds. The money columns are cash that
    moved and do not change."""
    view = orders.restate(
        {"symbol": lot["symbol"], "shares": int(lot["quantity"]), "cost": float(lot["buy_price"])},
        split.factor,
    )
    out = {"quantity": view["shares"], "buy_price": round(view["cost"], 6)}
    if lot.get("buy_level") is not None:
        out["buy_level"] = round(float(lot["buy_level"]) / split.factor, 6)
    if lot.get("target_price") is not None:
        out["target_price"] = round(float(lot["target_price"]) / split.factor, 6)
    return out


def apply_splits(conn, config: dict, *, when: datetime, arm: str, log=_log) -> dict:
    """Restate the open lots for every `live.splits` entry gone ex since the lot was bought, once each.

    Ledger-only (no broker), so it runs before the reconcile: a sell the broker adjusted for the split
    then fills against shares the ledger already counts the same way. Idempotent: each application is
    recorded with the lot in one transaction (`live_db.apply_lot_split`), so a second tick finds it
    done. The planner then sees new terms, so a resting sell at the old terms is cancelled and the
    new one placed. Returns {"problems", "applied", "alerts"}."""
    live = live_gates.live_block(config)
    splits, problems = live_checks.parse_splits(live)
    out: dict = {"problems": problems, "applied": [], "alerts": []}
    if not splits:
        return out
    today = when.astimezone(ET).date()
    day = today.isoformat()
    done = live_db.lot_splits(conn)
    for lot in live_db.open_lots(conn):
        for s in live_checks.due(splits, lot, today, done):
            update = restate_lot(lot, s)
            record = {
                "symbol": s.fund,
                "ex_date": s.ex_date,
                "to_shares": s.to,
                "for_shares": s.per,
                "shares_before": int(lot["quantity"]),
                "shares_after": update["quantity"],
                "price_before": float(lot["buy_price"]),
                "price_after": update["buy_price"],
                "applied_at": now_iso(),
            }
            if not live_db.apply_lot_split(conn, lot["position_id"], update, record):
                continue
            done.add((lot["position_id"], s.ex_date))
            what = (
                f"restated {lot['position_id']} for the {s.ratio} split of {s.fund} (ex {s.ex_date}): "
                f"{record['shares_before']} -> {record['shares_after']} shares"
            )
            log(what)
            out["applied"].append(lot["position_id"])
            _journal(conn, day=day, arm=arm, symbol=s.fund, mode="split", reason=what, accepted=True,
                     detail=record)  # fmt: skip
            if update["quantity"] < 1:
                alert = {"kind": "split_leaves_no_whole_share", "lot": lot["position_id"], "symbol": s.fund}
                out["alerts"].append(alert)
                _journal(conn, day=day, arm=arm, symbol=s.fund, mode="alert",
                         reason=f"split_leaves_no_whole_share {lot['position_id']}", accepted=False,
                         detail=alert)  # fmt: skip
            lot = {**lot, **update}
    return out


# --------------------------------------------------------------------------- positions cross-check
def check_positions(conn, broker, funds: list[str]) -> dict:
    """The ledger's open live shares per fund, with those a working buy has filled so far, against the
    broker's equity shares (`live_checks`). Read only. A read that raises, or a broker with no positions
    read, is unreadable, never empty."""
    ledger: dict[str, int] = {}
    for lot in _every_ledger(conn, live_db.open_lots):
        symbol = str(lot["symbol"]).upper()
        ledger[symbol] = ledger.get(symbol, 0) + int(lot["quantity"])
    filling: dict[str, int] = {}
    for o in _every_ledger(conn, live_db.open_orders):
        if o["side"] == "buy" and o["filled_shares"]:
            symbol, got = str(o["symbol"]).upper(), int(o["filled_shares"])
            ledger[symbol] = ledger.get(symbol, 0) + got
            filling[symbol] = filling.get(symbol, 0) + int(o["shares"]) - got
    try:
        rows = broker.positions()
    except Exception:  # noqa: BLE001
        rows = None
    return live_checks.cross_check(ledger, rows, funds, filling)


def short_funds(check: dict, held: list[str], kind: str | None = None) -> list[str]:
    """The funds that get no new sell: the broker holds fewer shares than the ledger says, or its shares
    could not be read, and such a sell could open a short. For a paper pair, whose account is a margin one,
    and a further real account of any `kind` (`check_cash`) but cash. The main account's sells are never
    held back."""
    margin = live_account.on_paper() or (live_account.login() is not None and kind != "cash")
    if not margin:
        return []
    if not check["readable"]:
        return sorted(set(held))
    return sorted(f for f, row in check["funds"].items() if row["broker"] < row["ledger"])


def cash_rule() -> Callable[[dict | None, float], dict]:
    """How this process's cash is read: a further real account never borrows, whatever kind it is."""
    return _cash.settled_cash if live_account.login() is None else _cash.own_cash


def check_cash(conn, broker, session: str) -> dict:
    """What new buys may spend: the broker's cash figures and the ledger's unsettled sales
    (`cherrypick.core.live.cash`). Read only. A read that raises, or a broker with no cash read, is
    unreadable, and new buys wait."""
    try:
        read = getattr(broker, "cash_funds", None)
        funds = read() if read else None
    except Exception:  # noqa: BLE001
        funds = None
    return cash_rule()(funds, live_db.unsettled_proceeds(conn, session))


# --------------------------------------------------------------------------- plan inputs
def _session_reference(conn, live: dict, symbol: str, when: datetime, cache_path: str) -> float | None:
    """The fund's reference close for this session: the cache's figure at the first tick inside
    `session_start` that has one, then that figure all session. The cache's own figure can change
    between reads (a posted close read at one hour and its running twin at another), and a moving level
    cancels and re-places a resting buy. The split restatement is still applied each tick on top."""
    today = when.astimezone(ET).date()
    session = today.isoformat()
    latched = live_db.reference_latch(conn, symbol, session)
    if latched is not None:
        return latched
    raw = provider.reference_close(cache_path, symbol, today)
    start = hhmm_to_min(live["session_start"], 8 * 60 + 15)
    if raw is not None and minute_of_day(when) >= start:
        live_db.save_reference_latch(conn, symbol, session, float(raw), now_iso())
    return raw


def _limits_value(live: dict) -> str:
    keys = (
        "lot_dollars",
        "max_open_lots",
        "max_open_lots_total",
        "max_open_lots_per_group",
        "max_open_dollars",
    )
    out = [
        f"{k} {live[k]:g}" if isinstance(live.get(k), (int, float)) else f"{k} {live.get(k)}" for k in keys
    ]
    own = live.get("ladders")
    for symbol in sorted(own) if isinstance(own, dict) else []:
        sets = own[symbol] if isinstance(own[symbol], dict) else {}
        said = ",".join(f"{k}={sets[k]}" for k in live_gates.LADDER_KEYS if k in sets)
        if said and not str(symbol).startswith("_"):
            out.append(f"{str(symbol).upper()} {said}")
    return "; ".join(out)


def note_limits_break(conn, live: dict, day: str) -> None:
    """Journal a sizing edit: one `live_limits` row dated the session it is first seen, the figures before
    it and after (`old_value` is empty on a ledger's first). A second edit on the same day is not
    recorded until the next day (one row per date and key). Best-effort: it never raises into the tick."""
    try:
        new = _limits_value(live)
        rows = [
            r
            for r in conn.execute(
                "SELECT new_value FROM measurement_breaks WHERE key = 'live_limits' ORDER BY id"
            )
        ]
        old = rows[-1][0] if rows else None
        if old == new:
            return
        live_db.record_measurement_break(
            conn,
            break_date=day,
            key="live_limits",
            old_value=old,
            new_value=new,
            note="Live sizing changed by hand; results before and after are not pooled."
            + (" live-shadow follows these limits." if live_account.login() is None else ""),
        )
    except Exception:  # noqa: BLE001
        _logger.exception("could not journal the live_limits break")


STALE_QUOTE_GATE = "stale_quote_gate"


def note_stale_gate_break(conn, day: str) -> None:
    """Journal, once, the session the stale-quote gate started refusing buys: what a live buy means
    changed that day (a fund with no quote inside the overnight bound takes none), so results either
    side are not pooled. Best-effort: it never raises into the tick."""
    try:
        if conn.execute("SELECT 1 FROM measurement_breaks WHERE key = ?", (STALE_QUOTE_GATE,)).fetchone():
            return
        live_db.record_measurement_break(
            conn,
            break_date=day,
            key=STALE_QUOTE_GATE,
            old_value=None,
            new_value=f"no_fresh_quote over {_analytics.OVERNIGHT_MAX_QUOTE_AGE_SECONDS:g}s",
            note="From this session a fund with no quote inside the overnight bound takes no new live "
            "buy (no_fresh_quote); resting buys stay. Results before and after are not pooled.",
        )
    except Exception:  # noqa: BLE001
        _logger.exception("could not journal the stale_quote_gate break")


PART_FILL_CANCEL = "part_fill_cancel"


def note_part_fill_break(conn, day: str) -> None:
    """Journal, once, the session the ladder started cancelling the rest of a part-filled buy: from then
    on such a buy is a smaller lot, sooner. Best-effort: it never raises into the tick."""
    try:
        if conn.execute("SELECT 1 FROM measurement_breaks WHERE key = ?", (PART_FILL_CANCEL,)).fetchone():
            return
        live_db.record_measurement_break(
            conn,
            break_date=day,
            key=PART_FILL_CANCEL,
            old_value=None,
            new_value=f"the rest of a part-filled buy is cancelled after {PART_FILL_WAIT_SECONDS}s",
            note="From this session a part-filled live buy has its rest cancelled and becomes a smaller "
            "lot with its own sell. Results before and after are not pooled.",
        )
    except Exception:  # noqa: BLE001
        _logger.exception("could not journal the part_fill_cancel break")


CAP_ON_FILLS = "cap_on_fills"


def note_cap_break(conn, day: str) -> None:
    """Journal, once, the session the account's caps stopped counting resting buys: more rungs rest from then
    on, and a full account cancels them. Best-effort: it never raises into the tick."""
    try:
        if conn.execute("SELECT 1 FROM measurement_breaks WHERE key = ?", (CAP_ON_FILLS,)).fetchone():
            return
        live_db.record_measurement_break(
            conn,
            break_date=day,
            key=CAP_ON_FILLS,
            old_value="a resting buy counted as a lot under every cap",
            new_value="only open lots count under the account's caps; a full account cancels its buys",
            note="From this session each symbol rests its own buys, and the account's caps are checked as "
            "they fill. Results before and after are not pooled.",
        )
    except Exception:  # noqa: BLE001
        _logger.exception("could not journal the cap_on_fills break")


def part_fills_due(working: list[dict], when: datetime) -> set[str]:
    """The client ids of part-filled buys whose rest is to be cancelled now: first seen part-filled at
    least `PART_FILL_WAIT_SECONDS` ago, by the ledger, so a restart does not start the wait again."""
    return {
        o["client_id"]
        for o in working
        if o["side"] == "buy"
        and o.get("part_filled_at")
        and (when - datetime.fromisoformat(o["part_filled_at"])).total_seconds() >= PART_FILL_WAIT_SECONDS
    }


def plan_inputs(conn, config: dict, rule: dict, *, when: datetime, cache_path: str) -> dict:
    live = live_gates.live_block(config)
    arm = str(live["arm"]).strip()
    today = when.astimezone(ET).date()
    session = today.isoformat()
    symbols = [str(s).upper() for s in live.get("symbols") or []]
    held = [lot for lot in live_db.open_lots(conn, arm) if lot.get("exit_reason") != REVIEW_MARK]
    max_age = float(paper_loop.defaults(config)["max_quote_age_seconds"])
    bids: dict[str, float | None] = {}
    marks: dict[str, float | None] = {}
    for symbol in dict.fromkeys([*symbols, *(lot["symbol"].upper() for lot in held)]):
        q = provider.quote(cache_path, symbol, max_quote_age_seconds=max_age)
        bids[symbol] = float(q["bid"]) if q else None
        # The breaker's mark only: before the streamer's own session a fund's bid may be minutes old, so
        # a held lot is marked at one up to the overnight age rather than tripping on no quote at all.
        # A bid older than that is still no mark, and the breaker still fails closed.
        if bids[symbol] is None:
            old = provider.quote(
                cache_path, symbol, max_quote_age_seconds=_analytics.OVERNIGHT_MAX_QUOTE_AGE_SECONDS
            )
            marks[symbol] = float(old["bid"]) if old else None
        else:
            marks[symbol] = bids[symbol]
    anchors = {}
    if rule["entry"] == "chain":
        anchors = {s: paper_loop.chain_anchor(live_db.lots_of(conn, arm, s)) for s in symbols}
    # The ledger's lots are restated by `apply_splits` before this runs, so the planner is given no
    # factor; only the reference close (the previous session's, from the cache) can still be on the
    # old side of a split, and `restated_reference` settles that against the fund's bid.
    splits, _ = live_checks.parse_splits(live)
    prev = _cal.previous_trading_day(today)
    working = [r for r in live_db.open_orders(conn) if r.get("order_id")]
    return {
        "ref_close": {
            s: live_checks.restated_reference(
                _session_reference(conn, live, s, when, cache_path),
                splits,
                s,
                bid=bids.get(s),
                prev_session=prev,
                today=today,
            )
            for s in symbols
        },
        # No quote inside the overnight bound: no new buy for the fund (`orders.plan`).
        "stale_quotes": [s for s in symbols if marks.get(s) is None],
        "lots": [
            {
                "id": lot["position_id"],
                "symbol": lot["symbol"],
                "shares": int(lot["quantity"]),
                "cost": float(lot["buy_price"]),
                "buy_date": lot["buy_session"],
            }
            for lot in held
        ],
        "working": [
            {"order_id": r["order_id"], "external_identifier": r["client_id"], "status": r["state"]}
            | ({k: r.get(k) for k in ("filled_shares", "fill_price")} if r.get("part_filled_at") else {})
            for r in working
        ],
        "part_filled": {r["client_id"] for r in working if r["side"] == "buy" and r.get("part_filled_at")},
        "part_due": part_fills_due(working, when),
        "buys_today": {s: live_db.bought_in_session(conn, arm, s, session) for s in symbols},
        "marks": marks,
        "anchors": anchors,
        "ended_ids": live_db.ended_unfilled(conn, session),
        "used_ids": live_db.used_client_ids(conn) if live_account.on_paper() else None,
        "id_tag": live_account.id_tag(),
    }


# --------------------------------------------------------------------------- apply and record
def _same_terms(prior: dict | None, detail: dict) -> bool:
    """Whether the last dry-run row for this intended order states the terms it states now."""
    if prior is None:
        return False
    try:
        old = json.loads(prior.get("detail") or "null")
    except ValueError:
        return False
    return isinstance(old, dict) and all(old.get(k) == detail.get(k) for k in ("shares", "limit", "tif"))


def validate_dry_run(config: dict) -> bool:
    """Whether a dry-run intent is sent to the broker for validation: on unless `live.validate_dry_run`
    is exactly false. Validation is the broker's own dry run (`Broker.place(spec, live=False)`): it
    checks the order and states its buying-power effect and fees, and places nothing."""
    return live_gates.live_block(config).get("validate_dry_run") is not False


def _validation(res: dict) -> dict:
    """The broker's verdict on one intended order, without the account: whether it was accepted,
    its problems, its buying-power effect and its fees, as the broker's dry run states them."""
    response = res.get("response") if isinstance(res.get("response"), dict) else {}
    out = {"ok": bool(res.get("ok"))}
    for key, value in (
        ("error", res.get("error")),
        ("problems", res.get("problems")),
        ("buying_power", res.get("buying_power")),
        ("fees", response.get("fee_calculation")),
        ("warnings", response.get("warnings")),
    ):
        if value:
            out[key] = value
    if res.get("validated") is False:  # Alpaca checks nothing ahead: the order was only built
        out["built_only"] = True
    return _masked(out)


def _masked(value: dict) -> dict:
    """The validation with any account number masked: the broker's own text (an error, a problem, a
    warning) can name one, and the intents also go to the checks file, which the journal's masking
    does not reach."""
    return json.loads(_redact.redact_accounts(json.dumps(value, default=str)))


def _prior_validation(prior: dict | None) -> dict | None:
    """The validation the last row for this intent holds, or None."""
    try:
        old = json.loads((prior or {}).get("detail") or "null")
    except ValueError:
        return None
    v = old.get("validation") if isinstance(old, dict) else None
    return v if isinstance(v, dict) else None


def _answered(v: dict | None) -> bool:
    """Whether a validation is the broker's answer: accepted, or refused with its reasons. A call that
    never reached an answer (the broker unreachable, a timeout) is not, and is asked again."""
    return isinstance(v, dict) and (v.get("ok") is True or bool(v.get("problems")))


def _validation_settled(prior: dict | None) -> bool:
    return _answered(_prior_validation(prior))


def dry_run_place(broker, spec: dict) -> dict:
    """The broker's own dry run of one order: it checks the order and states its buying-power effect and
    fees, and places nothing. The one call every dry-run validation, buy or sell check, goes through."""
    return broker.place(spec, False)


def _spec_terms(spec: dict) -> dict:
    """The terms of an order spec a dry-run row states: shares, limit and time in force."""
    leg = (spec.get("legs") or [{}])[0]
    return {"shares": leg.get("quantity"), "limit": spec.get("price"), "tif": spec.get("time_in_force")}


def _dry_row(conn, validate, unreachable, *, day, arm, symbol, mode, reason, detail, spec) -> bool:
    """Journal one dry-run row, with the broker's validation of `spec` when `validate` is given (not
    None): new, or its terms changed, or still without an answer. `detail` gets the validation in place.
    Returns whether the broker is now known unreachable this tick. A standing row with an answer keeps
    it; the journal collapses a repeat into a count and keeps the first detail, so a late answer is
    written onto that first row."""
    check = validate is not None
    prior = live_db.last_dry_run(conn, arm, symbol, reason, mode)
    same = _same_terms(prior, detail)
    retry = check and same and not _validation_settled(prior) and not unreachable
    if check and not unreachable and (not same or retry):
        try:
            detail["validation"] = _validation(validate(spec))
        except Exception as exc:  # noqa: BLE001 -- a validation that raised is no answer, not a stop
            detail["validation"] = _masked({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        unreachable = not _answered(detail["validation"])
    elif check and _prior_validation(prior) is not None:
        detail["validation"] = _prior_validation(prior)
    elif check:
        detail["validation"] = {"ok": False, "error": "not asked this tick: the broker gave no answer"}
    if not same:
        _journal(
            conn, day=day, arm=arm, symbol=symbol, mode=mode, reason=reason, accepted=True, detail=detail
        )
    elif retry:
        live_db.set_decision_detail(
            conn, prior["id"], _redact.redact_accounts(json.dumps(detail, default=str))
        )
    return unreachable


def _sell_check(conn, validate, unreachable, buy_id, shares, level, *, arm, day, rule) -> bool:
    """The broker's dry run of the sell a dry-run buy intent would lead to, so the `GTC Ext` order type
    and its fee lines are checked while the dry-run book holds no lot. The lot is hypothetical: built
    from the intent, priced by the planner's own sell, never saved, and its row is `sell_check`, not an
    intent, so nothing that reads intents (`--status`, the shadow report, the notifier) sees it."""
    sell = orders.hypothetical_sell(buy_id, shares, level, arm, rule)
    if sell is None:
        return unreachable
    detail = {"buy": buy_id, "lot": sell.lot, "hypothetical": True, **_spec_terms(sell.spec)}
    return _dry_row(
        conn, validate, unreachable, day=day, arm=arm, symbol=sell.symbol, mode="sell_check",
        reason=f"sell check {sell.symbol} {sell.external_identifier}", detail=detail, spec=sell.spec,
    )  # fmt: skip


def _part_filled(conn, action: dict) -> bool:
    row = live_db.order(conn, str(action.get("external_identifier"))) or {}
    return row.get("side") == "buy" and bool(row.get("part_filled_at"))


def _record_results(
    conn,
    results: list[dict],
    *,
    arm: str,
    day: str,
    dry: bool,
    account: str | None,
    validate: Callable[[dict], dict] | None = None,
    rule: dict | None = None,
) -> list[dict]:
    """Journal what the executor did. Returns the dry-run intents (the orders it would send), which
    `--status` lists; the journal takes one only when it is new or its terms changed since the last
    row for that client id, so a standing intent is one row and not one per minute.

    With `validate` (the broker's dry run), a new intent to place is validated once and the answer
    journaled with it (`validation`); a standing intent is validated again only while it has no
    answer, so a broker that was unreachable is asked again and one that answered is not. After the
    first call in a tick that gets no answer, the rest wait for the next tick: a broker that is down
    would otherwise cost every intent its full call deadline, one after another, inside one tick.

    With `validate` and the arm's `rule`, each new buy intent is also followed by a sell check (a
    `sell_check` row), the broker's dry run of the sell it would lead to; it shares that rule and that
    throttle."""
    intents: list[dict] = []
    unreachable = False
    for r in results:
        a = r["action"]
        spec = a.get("spec") or {}
        leg = (spec.get("legs") or [{}])[0]
        what = f"{a['kind']} {a['side']} {a['symbol']} {a.get('external_identifier')}"
        detail = {"reason": a.get("reason"), "lot": a.get("lot"), "ok": r.get("ok")}
        if spec:
            detail.update(_spec_terms(spec))
        if dry:
            reason = f"would {what}"
            check = validate if a["kind"] == "place" and spec else None
            unreachable = _dry_row(
                conn, check, unreachable, day=day, arm=arm, symbol=a["symbol"],
                mode="dry_run", reason=reason, detail=detail, spec=spec,
            )  # fmt: skip
            intents.append({"what": what, **detail})
            if check and rule is not None:  # a sell, or a spec that is not ours, builds no sell check
                unreachable = _sell_check(
                    conn, check, unreachable, a["external_identifier"], detail["shares"], detail["limit"],
                    arm=arm, day=day, rule=rule,
                )  # fmt: skip
            continue
        if not r.get("ok"):
            detail.update(error=r.get("error"), skipped=r.get("skipped"), uncertain=r.get("uncertain"),
                          unmet_gates=r.get("unmet_gates"))  # fmt: skip
            if a["kind"] == "cancel" and live_account.on_paper() and _part_filled(conn, a):
                # The Alpaca adapter confirms a cancel only of an order that never filled, so its answer
                # here is no refusal: the next reconcile reads how the order ended.
                _journal(conn, day=day, arm=arm, symbol=a["symbol"], mode="order", reason=what,
                         accepted=True, detail=detail)  # fmt: skip
            else:
                _journal(conn, day=day, arm=arm, symbol=a["symbol"], mode="refused",
                         reason=f"{what} failed", accepted=False, detail=detail)  # fmt: skip
            if a["kind"] == "cancel" and live_account.on_paper():
                # Alpaca took the request and has not finished it: the order's end is still ours.
                asked = {"client_id": a["external_identifier"], "cancel_requested_at": now_iso()}
                live_db.save_order(conn, asked)
            continue
        if a["kind"] == "place":
            live_db.save_order(
                conn,
                {
                    "client_id": a["external_identifier"],
                    "order_id": str(r["order_id"]),
                    "side": a["side"],
                    "symbol": a["symbol"],
                    "lot_id": a.get("lot"),
                    "shares": int(leg["quantity"]),
                    "limit_price": float(spec["price"]),
                    "time_in_force": spec.get("time_in_force"),
                    "account": account,
                    "state": "working",
                    "final": 0,
                    "placed_at": now_iso(),
                    "placed_session": day,
                    # An earlier cancel of this id is not this order's: kept, it would hide the broker's end.
                    "cancel_requested_at": None,
                },
            )
            if a["side"] == "sell" and a.get("lot"):
                live_db.save_position(
                    conn,
                    {
                        "position_id": a["lot"],
                        "sell_order_id": str(r["order_id"]),
                        "sell_client_id": a["external_identifier"],
                    },
                )
        else:
            live_db.save_order(
                conn, {"client_id": a["external_identifier"], "cancel_requested_at": now_iso()}
            )
        _journal(
            conn,
            day=day,
            arm=arm,
            symbol=a["symbol"],
            mode="order",
            reason=what,
            accepted=True,
            detail=detail,
        )
    return intents


NOT_ARMED_SYMBOL = "not_armed_symbol"


def uncovered(conn, config: dict) -> list[str]:
    """The listed symbols this account's arm was not given for: added since, they buy nothing until it is
    armed again. The record is read here, not at the tick's start, so one that ended since covers nothing. A
    paper pair has no arm."""
    if live_account.arm_exempt():
        return []
    return live_gates.arm_symbols(config, live_loop.arm_record(), live_db.traded_symbols(conn))["new"]


def _cycle(
    conn, broker, config, rule, *, when, cache_path, account, armed, halted, dry, log, stop_buys=None
) -> dict:
    """Splits, reconcile, the positions cross-check, then plan and apply. One pass."""
    live = live_gates.live_block(config)
    arm = str(live["arm"]).strip()
    day = when.astimezone(ET).date().isoformat()
    # Ledger only, so before the broker is read: lots restated for a split the human has declared.
    split = apply_splits(conn, config, when=when, arm=arm, log=log)
    rec = reconcile(conn, broker, config, when=when, account=account, log=log)
    summary: dict = {"reconcile": {k: v for k, v in rec.items() if v not in ([], 0)}}
    if split["applied"] or split["problems"]:
        summary["splits"] = {k: v for k, v in split.items() if v}
    if not rec["complete"]:
        return {**summary, "planned": False, "skipped": "reconcile_incomplete", "new_lots": rec["new_lots"]}
    summary["new_lots"], summary["closed_lots"] = rec["new_lots"], rec["closed_lots"]

    def note(mode: str, symbol: str, reason: str, detail=None) -> None:
        _journal(
            conn, day=day, arm=arm, symbol=symbol, mode=mode, reason=reason, accepted=False, detail=detail
        )

    for alert in rec["alerts"]:
        note("alert", str(alert.get("lot", "-")), alert["kind"], alert)
    if armed is None:  # reconcile only
        return {**summary, "planned": False}
    for lot in live_db.open_lots(conn, arm):
        if lot.get("exit_reason") == REVIEW_MARK:
            note("alert", lot["symbol"], f"{REVIEW_MARK} {lot['position_id']}")
    funds = [str(s).upper() for s in live.get("symbols") or []]
    check = check_positions(conn, broker, funds)
    block = dict(check["blocked"])
    for problem in split["problems"]:
        note("alert", "-", f"splits_invalid: {problem}")
    if split["problems"]:  # a split entry it cannot read may be a split it is not applying
        block.update({f: "splits_invalid" for f in funds})
    if not check["readable"]:
        note("alert", "-", "positions_unreadable: the broker's positions could not be read; no new buys")
    for fund, why in check["blocked"].items():
        if check["readable"]:
            note("alert", fund, why, check["funds"].get(fund))
    for fund, row in check["funds"].items():
        if row["status"] == "surplus" and fund not in check["blocked"]:
            _journal(conn, day=day, arm=arm, symbol=fund, mode="positions", accepted=True, detail=row,
                     reason=f"surplus: broker holds {row['broker']:g}, ledger {row['ledger']}; "
                            "the rest is not the ladder's and is left alone")  # fmt: skip
    summary["positions"] = {
        "readable": check["readable"],
        "blocked": check["blocked"],
        "funds": check["funds"],
    }
    cash = check_cash(conn, broker, day)
    summary["cash"] = cash
    if not cash["readable"]:
        note("alert", "-", f"{cash['reason']}; no new buys")
        block.update({f: "cash_unreadable" for f in funds if f not in block})
    further = live_account.login() is not None
    if further and live.get("borrow") is True:
        block = {**{f: "borrow_not_built" for f in funds}, **block}
    for fund in uncovered(conn, config):
        if live_loop.arm_record():  # an arm that ended under this tick is no news about a symbol
            note("alert", fund, NOT_ARMED_SYMBOL)
        block.setdefault(fund, NOT_ARMED_SYMBOL)
    note_limits_break(conn, live, day)
    note_stale_gate_break(conn, day)
    note_part_fill_break(conn, day)
    note_cap_break(conn, day)
    inputs = plan_inputs(conn, config, rule, when=when, cache_path=cache_path)
    the_plan = orders.plan(
        live,
        rule,
        when=when,
        armed=armed,
        halted=halted,
        block_buys=block,
        cash_limit=cash["limit"],
        stop_buys=stop_buys,
        hold_sells=short_funds(check, [lot["symbol"] for lot in inputs["lots"]], cash["kind"]),
        own_cash=further and cash["kind"] == "margin",
        **inputs,
    )
    for alert in the_plan.alerts:
        note("alert", str(alert.get("symbol", "-")), f"{alert['kind']} {alert.get('lot', '')}".strip(), alert)
    for text in the_plan.buys_blocked:
        symbol, _, why = text.partition(": ")
        # The breaker's row carries what tripped it: the figures, or the funds with no mark.
        breaker = the_plan.breaker if text in ("drawdown_breaker", "breaker_no_mark") else None
        note("blocked", symbol if why else "-", why or text, breaker)
    results = orders.Executor(broker, dry_run=dry, log=log).apply(the_plan)
    # In dry-run the broker still checks each new intent, through its own dry run, and places nothing.
    validate = partial(dry_run_place, broker) if dry and validate_dry_run(config) else None
    intents = _record_results(
        conn, results, arm=arm, day=day, dry=dry, account=account, validate=validate, rule=rule
    )
    _write_checks(
        {
            "at": now_iso(),
            "date": day,
            "positions": summary["positions"],
            "cash": cash,
            "splits": {
                "declared": [s.__dict__ for s in live_checks.parse_splits(live)[0]],
                "problems": split["problems"],
            },
            "intents": intents,
        }
    )
    summary.update(
        planned=True,
        plan=the_plan.as_dict(),
        placed=sum(1 for r in results if r["action"]["kind"] == "place" and r.get("ok")),
        cancelled=sum(1 for r in results if r["action"]["kind"] == "cancel" and r.get("ok")),
        failed=sum(1 for r in results if not r.get("ok")),
    )
    return summary


# --------------------------------------------------------------------------- the tick
def end_standing_arm_on_gate_off(off: list[str], when: datetime, log=_log) -> bool:
    """A person switched a gate off under a standing arm (`live_gates.switched_off`): start the arm's end,
    so real orders resume only after a fresh YES, even if the gate comes back on while the resting buys
    are still being cancelled. True when the record is marked."""
    log(f"disarm: switched off ({', '.join(off)}), ending the standing arm once no ladder buy rests")
    return _live.mark_disarming(
        live_account.arm_key(), at=when.isoformat(), actor="ladder-tick", reason="gate_off"
    )


def _buys_left(conn, broker) -> int | None:
    """Our buys still open by the broker's word or the ledger's, or None when the broker did not say."""
    try:
        working = broker.working_orders()
    except Exception:  # noqa: BLE001 -- unknown is not zero
        return None
    left = {str(r["client_id"]) for r in live_db.open_orders(conn) if r["side"] == "buy"}
    for w in working:
        eid = str(w.get("external_identifier") or "")
        if (orders.parse_id(eid) or {}).get("side") == "buy":
            left.add(eid)
    return len(left)


def _settle_disarm(conn, broker, summary: dict, *, arm: str, when: datetime, log=_log) -> None:
    """End a disarm under way when nothing of ours is left to cancel, else say how long it has waited.
    A pass that could not read the broker, or in which an order failed (a late fill's sell included),
    leaves the record for the next tick."""
    left = _buys_left(conn, broker)
    summary["disarming"], summary["buys_left"] = True, left
    if left == 0 and not summary.get("unread") and not summary.get("failed"):
        log("disarm: no ladder buy rests at the broker; ending the arm")
        summary["disarmed"] = live_loop.finish_disarm()
        return
    mark = _live.disarming(live_loop.arm_record()) or {}
    try:
        waited = (when - datetime.fromisoformat(str(mark.get("at")))).total_seconds() / 60
    except (TypeError, ValueError):
        return
    if waited >= DISARM_SLOW_MINUTES:
        _journal(
            conn, day=when.date().isoformat(), arm=arm, symbol="-", mode="alert", reason="disarm_slow",
            accepted=False, detail={"buys_left": left, "since": mark.get("at")},
        )  # fmt: skip


def _unsold_lots(conn, arm: str) -> list[str]:
    """Open lots with no sell working, less the partly sold ones that wait for a person."""
    selling = {r["lot_id"] for r in live_db.open_orders(conn) if r["side"] == "sell"}
    return [
        lot["position_id"]
        for lot in live_db.open_lots(conn, arm)
        if lot["position_id"] not in selling and lot.get("exit_reason") != REVIEW_MARK
    ]


def _end_in_dry_run(config, conn, *, when: datetime, log=_log) -> bool:
    """End a disarm while `live.dry_run` is on. A dry run sends nothing, a cancel included, so a buy left
    from when it was off is alerted and stays the person's to cancel."""
    left = _ledger_buys(conn)
    if left:
        own = conn is None
        conn = live_db.connect() if own else conn
        try:
            arm = str(live_gates.live_block(config).get("arm") or "").strip()
            _journal(conn, day=when.date().isoformat(), arm=arm, symbol="-", mode="alert",
                     reason="disarm_in_dry_run", accepted=False, detail={"buys_left": left})  # fmt: skip
        finally:
            if own:
                conn.close()
        log(f"disarm: live.dry_run is on, so {left} resting ladder buy(s) were NOT cancelled: check them")
    return live_loop.finish_disarm()


def _cancel_only(conn, broker, config, *, reason: str, when: datetime, account, log) -> dict:
    """The pass for a tick whose gates allow no plan because a person switched live off: record what
    filled, cancel every resting buy, record again. It places nothing, a sell included, so a lot it finds
    is alerted."""
    arm = str(live_gates.live_block(config).get("arm") or "").strip()
    day = when.date().isoformat()
    recs = [reconcile(conn, broker, config, when=when, account=account, log=log)]
    out: dict = {"cancelled": 0, "failed": 0}
    try:
        the_plan = orders.cancel_buys(broker.working_orders(), reason)
    except Exception as exc:  # noqa: BLE001 -- the next tick asks again
        log(f"cancel pass could not read the working orders ({type(exc).__name__}: {exc})")
        the_plan = None
    if the_plan is not None and the_plan.cancels:
        results = orders.Executor(broker, log=log).apply(the_plan)
        _record_results(conn, results, arm=arm, day=day, dry=False, account=account)
        out["cancelled"] = sum(1 for r in results if r.get("ok"))
        recs.append(reconcile(conn, broker, config, when=when, account=account, log=log))
    # A cancel that failed because the buy had filled is no failure; one that left it resting is counted
    # by `_buys_left`.
    out["unread"] = the_plan is None or not recs[-1]["complete"]
    out["new_lots"] = [lot for r in recs for lot in r["new_lots"]]
    for alert in [a for r in recs for a in r["alerts"]]:
        _journal(conn, day=day, arm=arm, symbol=str(alert.get("lot", "-")), mode="alert",
                 reason=alert["kind"], accepted=False, detail=alert)  # fmt: skip
    for lot in live_db.open_lots(conn, arm):
        if lot["position_id"] in out["new_lots"]:
            _journal(conn, day=day, arm=arm, symbol=lot["symbol"], mode="alert", accepted=False,
                     reason=f"lot_without_sell {lot['position_id']}",
                     detail={"lot": lot["position_id"], "shares": lot["quantity"]})  # fmt: skip
    live_db.record_iteration(
        conn, ran_at=time.time(), session_date=day, phase="cancel_only",
        status="skipped" if out["unread"] else "ok", open_positions=len(live_db.open_lots(conn, arm)),
        actions_taken=out["cancelled"], note=reason,
    )  # fmt: skip
    return out


#: Gates on new buys that `orders.plan` answers itself, for every account: it decides whether a resting
#: buy stays, which a plain "no new buy" cannot say.
PLANNER_READS = frozenset({"halt.flag", "live.on_halt", "session.half_day", "arm.disarming"})


def run_once(
    config: dict,
    *,
    broker=None,
    broker_factory: Callable[[dict], object] | None = None,
    conn=None,
    cache_path: str | None = None,
    when: datetime | None = None,
    designated: str | None = None,
    force: bool = False,
    log=_log,
) -> dict:
    """One live tick. `broker` (or `broker_factory`) is the injected seam: the adapter in production,
    a fake in tests. With neither, the adapter is built here, after the gates have passed."""
    when = (when or now_et()).astimezone(ET)
    today = when.date()
    day = today.isoformat()
    now_min = minute_of_day(when)
    live = live_gates.live_block(config)
    summary: dict = {"ok": True, "date": day, "order_path": True, "dry_run": dry_run(config)}
    if not force and not _cal.is_trading_day(today):
        return {**summary, "skipped": "not_a_trading_day"}

    # 0. the dead-man's switch, before any broker read. A paper pair has no arm: the record on file is the
    # real account's, so it is neither read nor removed, and the session's hours stand for it.
    exempt = live_account.arm_exempt()
    record = None if exempt else live_loop.arm_record()
    armed_for = (record or {}).get("date")
    if live_gates.dry_run_went_live(config, record):
        # A standing arm given in dry-run never stands for real orders, whatever its date.
        log("self-disarm: the standing arm was given in dry-run and live.dry_run is now false")
        live_loop.uninstall_task(actor="ladder-tick", reason="dry_run_went_live")
        return {**summary, "armed_today": False, "skipped": "disarmed", "disarmed": True}
    standing = exempt or live_gates.standing_arm(config, record)
    dry = dry_run(config)
    cancel_only = False
    if live_gates.standing_reason(config, record) == "arm_persists_off" and armed_for != day and not dry:
        # A standing arm whose key a person turned off: it may have buys resting, so it ends as a disarm.
        cancel_only = _live.mark_disarming(
            live_account.arm_key(), at=when.isoformat(), actor="ladder-tick", reason="record_not_today"
        )
        record = live_loop.arm_record()
    if armed_for is not None and armed_for != day and not standing and not cancel_only:
        log(f"self-disarm: arm stamp is {armed_for!r}, today is {day}")
        live_loop.uninstall_task(actor="ladder-tick", reason="record_not_today")
        armed_for, record = None, None
    if standing:
        armed_for = day  # a standing arm holds every trading day; its hours are read below

    # 1. the gates that block everything (the arm is read below)
    gates = live_loop.gates_now(config, designated=designated, when=when)
    blockers = [g for g in live_gates.unmet(gates) if g.blocks == "all" and g.name != "arm.record"]
    summary["armed_today"] = armed_for == day
    seam = dict(broker=broker, broker_factory=broker_factory, conn=conn)
    if blockers or cancel_only:
        out = {**summary, "skipped": "gates_unmet", "unmet_gates": [g.name for g in blockers]}
        off = [] if exempt else live_gates.switched_off(config, suite_switch=live_loop.suite_switch())
        ending = _live.disarming(record) is not None
        if off and standing and not ending:
            ending = end_standing_arm_on_gate_off(off, when, log)
        # A per-day arm keeps its record when a switch goes off, and loses its resting buys.
        resting = bool(off) and armed_for == day and _ledger_buys(conn) > 0
        if (ending or resting) and not dry:
            log("tick: live is off or ending: cancelling resting buys, placing nothing")
            out.update(_wind_down(config, seam, ending=ending, when=when, designated=designated, log=log))
            if out.get("disarmed"):
                return out
        elif ending:
            return {**out, "disarmed": _end_in_dry_run(config, conn, when=when, log=log)}
        else:
            log("tick: gates unmet, nothing read: " + "; ".join(f"{g.name}: {g.reason}" for g in blockers))
        # The self-disarm still happens: an arm record left valid past disarm_at reads to the
        # supervisor's watchdog as a failed self-disarm, and it sets the suite-wide halt flag.
        if armed_for == day and not standing and now_min >= live_gates.disarm_minute(config):
            log(f"disarm: past disarm_at ({live.get('disarm_at')}) with gates unmet; nothing was read")
            live_loop.uninstall_task(actor="ladder-tick", reason="past_disarm_at_gates_unmet")
            out["disarmed"] = True
        return out

    start_min = hhmm_to_min(live.get("session_start") or live_gates.DEFAULT_SESSION_START, 8 * 60 + 15)
    end_min = live_gates.disarm_minute(config)
    armed_day = armed_for == day
    disarm_tick = armed_day and now_min >= end_min
    in_window = armed_day and (start_min <= now_min < end_min or disarm_tick)
    if disarm_tick:
        # The cancel pass runs while the arm still counts: gates are read as of a minute before disarm_at.
        gate_when = when.replace(hour=(end_min - 1) // 60, minute=(end_min - 1) % 60, second=0, microsecond=0)
        gates = live_loop.gates_now(config, designated=designated, when=gate_when)
    else:
        gate_when = when
    armed_ok = live_gates.ready(gates) and in_window
    halted = not next(g.ok for g in gates if g.name == "halt.flag")
    # What stops a paper pair's buys and nothing else; the planner reads `PLANNER_READS` itself.
    stop_buys = "; ".join(
        g.name for g in live_gates.unmet(gates)
        if exempt and g.blocks == "new_buys" and g.name not in PLANNER_READS
    )  # fmt: skip
    ending = _live.disarming(record) is not None
    if ending:
        if dry:
            done = _end_in_dry_run(config, conn, when=when, log=log)
            return {**summary, "skipped": "disarmed", "disarmed": done}
        stop_buys = "disarming"

    if not looplock.acquire(once_lock_path(), 180, alive=looplock.pid_alive):
        return {**summary, "skipped": "another live tick is running"}
    try:
        if broker is None:
            broker = (broker_factory or make_broker)(config)
        if isinstance(broker, _Gated):
            broker.gate_when = gate_when
        own = conn is None
        conn = conn if conn is not None else live_db.connect()
        try:
            out = _tick(
                config, broker, conn, summary,
                when=when, cache_path=cache_path or provider.stream_cache_path(config),
                designated=designated, armed=armed_ok, halted=halted, dry=dry,
                in_window=in_window, disarm_tick=disarm_tick, standing=standing, log=log,
                stop_buys=stop_buys or None, ending=ending,
            )  # fmt: skip
            if ending and not out.get("disarmed"):
                arm = str(live["arm"]).strip()
                # Before `session_start` a pass records fills and plans nothing, so a lot it found has no
                # sell yet: the arm stays until a pass in the session has placed it.
                out["unread"] = bool(out.get("skipped")) or (not armed_ok and bool(_unsold_lots(conn, arm)))
                _settle_disarm(conn, broker, out, arm=arm, when=when, log=log)
            return out
        finally:
            if own:
                conn.close()
    finally:
        looplock.release(once_lock_path())


def _ledger_buys(conn) -> int:
    """Buys the ledger holds open, 0 when it cannot be read: only a reason to look at the broker."""
    if conn is None:
        return live_loop.resting_buys() or 0
    return sum(1 for r in live_db.open_orders(conn) if r["side"] == "buy")


def _wind_down(config, seam: dict, *, ending: bool, when: datetime, designated, log) -> dict:
    """`_cancel_only` under the tick's lock, then, for an arm that is ending, `_settle_disarm`."""
    if not looplock.acquire(once_lock_path(), 180, alive=looplock.pid_alive):
        return {"skipped": "another live tick is running"}
    try:
        broker = seam["broker"]
        if broker is None:
            broker = (seam["broker_factory"] or make_broker)(config)
        conn = seam["conn"] if seam["conn"] is not None else live_db.connect()
        try:
            account = _redact.mask_account(designated if designated is not None else live_loop._designated())
            reason = "disarming" if ending else "switched_off"
            out = _cancel_only(conn, broker, config, reason=reason, when=when, account=account, log=log)
            if ending:
                arm = str(live_gates.live_block(config).get("arm") or "").strip()
                _settle_disarm(conn, broker, out, arm=arm, when=when, log=log)
            return out
        finally:
            if seam["conn"] is None:
                conn.close()
    finally:
        looplock.release(once_lock_path())


def _tick(
    config,
    broker,
    conn,
    summary,
    *,
    when,
    cache_path,
    designated,
    armed,
    halted,
    dry,
    in_window,
    disarm_tick,
    log,
    standing=False,
    stop_buys=None,
    ending=False,
):
    live = live_gates.live_block(config)
    arm = str(live["arm"]).strip()
    day = when.astimezone(ET).date().isoformat()
    account = _redact.mask_account(designated if designated is not None else live_loop._designated())
    rule = orders.arm_rule(config)
    # 2. broker truth against ledger belief
    summary["orphans"] = sweep_orphans(conn, broker, log)
    if summary["orphans"] is None:
        live_db.record_iteration(
            conn, ran_at=time.time(), session_date=day, phase="sweep_failed", status="skipped"
        )
        return {**summary, "skipped": "orphan_sweep_unreadable"}
    if rule is None:
        return {**summary, "skipped": "no_arm_rule"}
    # 3-4. reconcile, then (inside the window, armed) plan and apply
    passes = []
    cycle = dict(config=config, rule=rule, when=when, cache_path=cache_path, account=account,
                 halted=halted, dry=dry, log=log, stop_buys=stop_buys)  # fmt: skip
    first = _cycle(conn, broker, armed=armed if in_window else None, **cycle)
    passes.append(first)
    tried_cancel = any(a["kind"] == "cancel" for a in (first.get("plan") or {}).get("actions", []))
    if (disarm_tick or ending) and not first.get("skipped") and (tried_cancel or first.get("new_lots")):
        # A buy may have filled as it was cancelled: read again and rest its sell before disarming.
        passes.append(_cycle(conn, broker, armed=armed, **cycle))
    summary.update(passes[-1])
    summary["passes"] = len(passes)
    if disarm_tick and standing:
        log(f"session end: past disarm_at ({live.get('disarm_at')}); buys cancelled, the standing arm stays")
    elif disarm_tick:
        log(f"disarm: past disarm_at ({live.get('disarm_at')}); buys cancelled, disarming")
        live_loop.uninstall_task(actor="ladder-tick", reason="past_disarm_at")
        summary["disarmed"] = True
    phase = "dry_run" if dry and in_window else "live" if in_window else "reconcile"
    live_db.record_iteration(
        conn,
        ran_at=time.time(),
        session_date=day,
        phase=phase,
        status="ok" if not summary.get("skipped") else "skipped",
        open_positions=len(live_db.open_lots(conn, arm)),
        actions_taken=int(summary.get("placed") or 0) + int(summary.get("cancelled") or 0),
        note=summary.get("skipped"),
    )
    return summary
