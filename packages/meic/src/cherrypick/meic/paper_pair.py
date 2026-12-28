"""What a paper pair (`live_accounts."alpaca.paper"`) does that a real account does not.

The tick is the live loop's own (`live_loop.run_once`): the same entry gates, stops, settlement and
duplicate-order protection. Around it, a paper pair

- runs without the daily arm and without `enable_live_trading`. Its own `enabled`, limits, kill criteria
  and entry window still bind it, and so does the suite halt flag;
- keeps one ledger per `stage` (`paths.STAGES`): `dry_run` sends nothing, `trial` sends and is read by no
  comparison, `on` counts from `start_date`. A stage left behind with something in it is managed until it
  is flat, and enters nothing;
- stops for a person when an order fills in part. Nothing is sent to repair it;
- records Alpaca's published fees, because the paper account charges none.

A gate that is not met blocks its ENTRIES. Closes are held back only by a missing symbol or account.
`check` reads one session back and says whether the stage did what it should."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime
from typing import Any

from cherrypick.core import jsonio as _jsonio
from cherrypick.core import livepositions as _livepos
from cherrypick.core import looplock as _looplock
from cherrypick.core.alpaca import fees as _fees

from cherrypick.meic import live_account as _live_account
from cherrypick.meic import paper
from cherrypick.meic import paths as _paths

FEES_SOURCE = "modeled_alpaca"
DEPLOY_NOTE = (
    "account_deploy_limit_pct is not applied: Alpaca has no preflight to read it from. "
    "max_open_bp_dollars still caps the pair."
)
_OURS = ("meic-", "cp-")  # how the identifiers this module's orders carry begin
_HELD = "status IN ('pending', 'open', 'partial', 'partial_entry')"
_ENTRY_TICK_GAP_MINUTES = 5


def _ll():
    from cherrypick.meic import live_loop  # it imports this module, so not at the top

    return live_loop


def _rows(db_path, sql: str, params: tuple = ()) -> list[dict]:
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(sql, params)]


# --------------------------------------------------------------------------- gates
def stage_refusal() -> list[str]:
    """Why the adapter may not send an order now, by the LEDGER being worked on. A trial condor still held
    after the config went back to `dry_run` must be closable, so the config's stage is not what is read."""
    stage = _paths.live_stage()
    return [] if stage in ("trial", "on") else [f"the {stage or 'unset'} stage sends no order"]


def act_gates(config: dict, designated: str | None) -> list[str]:
    """What must hold before the pair does anything at the broker, a close included."""
    unmet = []
    if not str((config.get("live") or {}).get("symbol") or "").strip():
        unmet.append("live.symbol is unset")
    shared = _live_account.shared_account_problem(config)
    if shared:
        unmet.append(shared)
    if not designated:
        unmet.append("no designated account -- run `python -m cherrypick.core.alpaca designate`")
    return unmet


def config_problems(config: dict) -> list[str]:
    """What is wrong with the pair's own keys, for `readiness`. They block entries."""
    live = config.get("live") or {}
    out = []
    if (live.get("resting_stop") or {}).get("enabled"):
        out.append("resting_stop.enabled is true: Alpaca takes no stop on a spread; the loop closes a side")
    if live.get("stage") == "on":
        try:
            date.fromisoformat(str(live.get("start_date")))
        except ValueError:
            out.append("start_date_missing: the `on` stage needs the first date that counts (YYYY-MM-DD)")
    return out


def holds(db_path) -> bool:
    """Whether a stage's ledger has anything left to manage, from any day. Unreadable counts as yes."""
    ll = _ll()
    try:
        if ll._read_intents(str(db_path)):
            return True
        return bool(ll._ledger_rows(str(db_path), _HELD, ()))
    except (ll.IntentsUnreadable, ll.LedgerUnreadable):
        return True


def other_stages_held() -> list[str]:
    """The stages besides the one in force whose ledger still holds something."""
    now = _paths.live_stage()
    return [
        s
        for s in _paths.STAGES
        if s != now and _paths.stage_db_path(s).exists() and holds(_paths.stage_db_path(s))
    ]


def stage_blockers(config: dict, today: str) -> list[str]:
    """Why the stage in force opens nothing yet: another stage's trade is still in the one account, where
    a second would net against it, or `on` has not reached its first date."""
    live = config.get("live") or {}
    out = [f"{stage}_not_flat" for stage in other_stages_held()]
    if live.get("stage") == "on" and today < str(live.get("start_date") or ""):
        out.append(f"before_start_date ({live['start_date']})")
    return out


# --------------------------------------------------------------------------- stopped for a person
def _stopped_path():
    return _paths.live_account_dir() / "stopped.json"


def stopped() -> dict[str, dict]:
    """The orders that filled in part and wait for a person: {ic_order_id: {stage, what, at, detail}}."""
    path = _stopped_path()
    if not path.exists():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = None
    return doc if isinstance(doc, dict) else {"?": {"what": "unreadable", "detail": str(path)}}


def stopped_blockers() -> list[str]:
    """Read where the entry is decided, so a partial fill found this tick blocks this tick's entry."""
    return [f"partial_fill ({i})" for i in stopped()]


def note_partial(trade: dict, what: str, status: dict, log: Callable[[str], None]) -> None:
    """Record, once, that `what` (`entry`, or a side's close) filled in part."""
    held = stopped()
    if held.get(trade["ic_order_id"], {}).get("what") == what:
        return
    fills = [f"{f.get('action')} {f.get('quantity')} {f.get('symbol')}" for f in status.get("fills") or []]
    held[trade["ic_order_id"]] = {
        "stage": _paths.live_stage(),
        "what": what,
        "at": _ll()._pl._now_et().isoformat(timespec="seconds"),
        "detail": "; ".join(fills),
    }
    _jsonio.write_json_atomic(_stopped_path(), held, indent=2, default=str)
    log(
        f"CRITICAL: {what} of {trade['ic_order_id']} filled in part ({'; '.join(fills)}) -- nothing is sent to "
        "repair it and no new entry opens until a person flattens it at Alpaca and runs --acknowledge"
    )


def acknowledge(ic_order_id: str, pnl: float | None, broker) -> dict:
    """A person's word that a partly filled condor is flat: its row closes at `pnl`, the gross dollars it
    made or lost, and entries may open again. Refused while Alpaca still lists one of its contracts."""
    held = stopped()
    item = held.get(ic_order_id)
    if item is None:
        return {"ok": False, "error": f"{ic_order_id} is not waiting for anyone", "waiting": sorted(held)}
    if pnl is None:
        return {"ok": False, "error": "--acknowledge needs --pnl, the gross dollars it made or lost"}
    _live_account.use_stage(item["stage"])
    trade = _ll()._trade_row(ic_order_id, str(_paths.live_db_path()))
    if trade is None:
        return {"ok": False, "error": f"{ic_order_id} is not in the {item['stage']} ledger"}
    try:
        listed = {_symbol(p["symbol"]) for p in broker.positions()}
    except Exception as exc:  # noqa: BLE001 -- unknown is not flat
        return {"ok": False, "error": f"positions unreadable: {type(exc).__name__}: {exc}"}
    still = sorted(listed & {_symbol(trade.get(k)) for k in _ll()._LEG_KEYS})
    if still:
        return {"ok": False, "error": "Alpaca still lists its contracts", "contracts": still}
    fields = {
        "status": "stopped",
        "exit_time": str(_ll()._pl._now_et()),
        "exit_reason": "partial_fill",
        "pnl": pnl,
    }
    for side in _ll()._closing_sides(trade):
        if not broker.status(trade[f"{side}_stop_order_id"]).get("terminal"):
            return {"ok": False, "error": f"the {side} close is still working: cancel it at Alpaca first"}
        fields[f"{side}_stop_fill_status"] = "partial"  # answered for: no later tick asks about it again
    saved = paper._update_trade(
        ic_order_id,
        fields,
        str(_paths.live_db_path()),
    )
    if saved.get("ok") is False:
        return saved
    del held[ic_order_id]
    _jsonio.write_json_atomic(_stopped_path(), held, indent=2, default=str)
    return {"ok": True, "acknowledged": ic_order_id, "pnl": pnl, "waiting": sorted(held)}


def _symbol(symbol: Any) -> str | None:
    """A contract by its OCC name, from either the ledger's spelling or a broker's."""
    try:
        return _ll().live_orders.order_symbol(symbol)
    except ValueError:
        return str(symbol) if symbol else None


# --------------------------------------------------------------------------- fees
def fee_rates() -> dict:
    """Alpaca's schedule with the suite config's `broker.alpaca_fees` laid over it."""
    broker = _live_account._suite_config().get("broker")
    return _fees.schedule((broker or {}).get("alpaca_fees"))


def _order_fills(trade: dict, broker) -> list[dict]:
    """Every execution on a closed condor's orders. Raises when one that filled does not show all of it: a
    fee on three legs of four would pass for the whole. Only a condor a person closed is short of legs."""
    fills: list[dict] = []
    for column in ("put_spread_entry_order_id", "put_stop_order_id", "call_stop_order_id"):
        side = column.split("_")[0]
        if not trade.get(column):
            continue
        order = broker.status(trade[column])
        filled = "entry" in column or trade.get(f"{side}_stop_fill_status") == "filled"
        if order.get("error") or (
            filled and order.get("status") != "filled" and trade["exit_reason"] != "partial_fill"
        ):
            raise ValueError(f"order {trade[column]} does not show its fills")
        fills += order.get("fills") or []
    return fills


def record_fees(db_path: str, broker, log: Callable[[str], None]) -> int:
    """Give each closed condor Alpaca's fee in place of the tastytrade model the exit wrote. Alpaca rounds a
    day's sums, not a trade's, so a day's condors are charged in entry order and add up to that day's
    total. Until the fills can be read the row has no fee, which the kill check refuses to score."""
    closed = "exit_time IS NOT NULL AND status != 'cancelled'"
    if not (
        days := _rows(
            db_path, f"SELECT DISTINCT trade_date AS d FROM ic_trades WHERE {closed} AND fees_source IS NULL"
        )
    ):
        return 0
    done = 0
    for day in (r["d"] for r in days):
        trades = _rows(
            db_path,
            f"SELECT * FROM ic_trades WHERE {closed} AND trade_date = ? ORDER BY entry_time, id",
            (day,),
        )
        try:
            rates, fills, before, charged = fee_rates(), [], 0.0, []
            for trade in trades:
                fills += _order_fills(trade, broker)
                total = _fees.day_fees(fills, rates=rates)["total"]
                charged.append((round(total - before, 2), FEES_SOURCE, trade["ic_order_id"]))
                before = total
        except Exception as exc:  # noqa: BLE001 -- no fee is better than another broker's
            log(f"fees for {day} not recorded, retried next tick: {type(exc).__name__}: {exc}")
            charged = [(None, None, t["ic_order_id"]) for t in trades if t["fees_source"] is None]
        with closing(sqlite3.connect(db_path, timeout=5)) as con:
            # What Alpaca charges at expiry is not published, so the settlement share stays unknown.
            con.executemany(
                "UPDATE ic_trades SET fees = ?, fees_source = ?, settlement_fees = NULL WHERE ic_order_id = ?",
                charged,
            )
            con.commit()
        done += sum(1 for fee, *_ in charged if fee is not None)
    return done


# --------------------------------------------------------------------------- the tick
def tick(config: dict, designated: str | None) -> int:
    """One minute of the pair: each stage left holding something, then the stage in force."""
    ll = _ll()
    now = ll._pl._now_et()
    today, stage = now.strftime("%Y-%m-%d"), _paths.live_stage()
    others = other_stages_held()
    here = _paths.live_db_path().exists() and holds(_paths.live_db_path())
    idle = ll._live_account.enabled_problem(config)
    if ll._now_min(now) >= ll.disarm_min(config):
        idle = f"past disarm_time {ll._live_cfg(config).get('disarm_time') or ll.DEFAULT_DISARM}"
    if idle and not others and not here:
        return _say({"ok": True, "idle": idle})
    unmet = ll.readiness(config, designated=designated)
    cannot_act = act_gates(config, designated)
    if cannot_act:
        return ll._fail({"ok": False, "error": "live gates unmet", "unmet": unmet})
    block = [u for u in dict.fromkeys([*unmet, *([idle] if idle else [])])]

    # One lock for the account, not the stage: an edit mid-tick must not put two ticks on one account.
    if not _looplock.acquire(ll._once_lock_path(), 180, alive=_looplock.pid_alive):
        return _say({"ok": True, "skipped": "another live tick is running"})
    try:
        worst = 0
        for s in others:
            _live_account.use_stage(s)
            _settle_past(config, designated, today)
            if holds(_paths.live_db_path()):
                worst = max(worst, _run(config, designated, [*block, f"stage is now {stage}"]))
        _live_account.use_stage(stage)
        left = _settle_past(config, designated, today)
        if idle and not holds(_paths.live_db_path()):
            return worst
        return max(worst, _run(config, designated, [*block, *stage_blockers(config, today), *left]))
    finally:
        _live_account.use_stage(stage)
        _looplock.release(ll._once_lock_path())


def _say(payload: dict) -> int:
    print(json.dumps(payload, default=str))
    return 0


def _settle_past(config: dict, designated: str | None, today: str) -> list[str]:
    """Settle what an earlier session left open, each day at its own official close: no other job does it
    for a paper pair. Returns why the ledger still has a past session open, as entry blockers."""
    ll, db_path = _ll(), str(_paths.live_db_path())
    if not _paths.live_db_path().exists():
        return []
    ll._ensure_live_schema(db_path)
    try:
        overdue = ll.overdue_settlement(db_path, today)
    except ll.LedgerUnreadable as exc:
        return [f"ledger unreadable: {exc}"]
    if not overdue:
        return []
    broker = ll.make_broker(config, designated)
    for item in overdue:
        if item["pending_entries"]:  # a day order from a session that ended: ask how it ended
            for row in ll._ledger_rows(db_path, "trade_date = ? AND status = 'pending'", (item["session"],)):
                snapshot = {"date": item["session"], "leg_quotes": {}}
                ll._confirm_fills(
                    row["symbol"], snapshot, db_path, ll._SettleBroker(broker), log=ll._tick_log
                )
    settled = ll.settle_overdue(config, db_path, today, log=ll._quiet, broker_fn=lambda: broker)
    record_fees(db_path, broker, ll._quiet)
    if not settled["ok"]:
        return [settled["error"]]
    return [f"unsettled ({x['session']}: {x['reason']})" for x in settled["left"]]


def _run(config: dict, designated: str | None, block: list[str]) -> int:
    """One pass of the shared tick over the stage's ledger, and the line `check` reads."""
    ll = _ll()
    report: dict = {}
    rc = ll._tick(config, designated, [], True, extra_block=block, report=report)
    entry = report.get("entry") or {}
    now = ll._pl._now_et()
    line = {
        "at": now.isoformat(timespec="seconds"),
        "date": now.strftime("%Y-%m-%d"),
        "ok": rc == 0,
        "error": report.get("error"),
        "entry": entry.get("entry"),
        "reason": entry.get("reason") or "; ".join(entry.get("blocked") or []) or None,
        "limit": entry.get("net_credit"),
        "ic_order_id": entry.get("ic_order_id"),
        "orphans": report.get("orphans"),
        **_account_state(ll.make_broker(config, designated), config, now),
    }
    with open(_paths.live_data_dir() / "ticks.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(line, default=str) + "\n")
    return rc


def _account_state(broker, config: dict, now: datetime) -> dict:
    """What Alpaca itself says after the tick: orders of ours no stage's ledger knows, and whether its
    positions are the ledgers' legs. None where that cannot be told: a fill still pending, or a contract
    past its close, which a broker lists until the next morning."""
    ll = _ll()
    out: dict = {"unknown_orders": None, "positions_match": None, "read_error": None}
    try:
        known = {i for db in _paths.live_ledgers() for i in ll._known_order_ids(str(db))}
        out["unknown_orders"] = sum(
            str(o.get("external_identifier") or "").startswith(_OURS) and str(o["order_id"]) not in known
            for o in broker.orders_today()
        )
        books = [ll.expected_legs(config, str(db)) for db in _paths.live_ledgers()]
        today = now.strftime("%Y-%m-%d")
        settle = paper._time_to_minutes(paper.load_base_config().get("expiration_settlement_time", "16:00"))
        if ll._now_min(now) < settle and not any(b["pending"] for b in books):
            ours = _livepos.expected_legs(leg for b in books for leg in b["legs"])
            symbols = {str((config.get("live") or {}).get("symbol")).upper(), *(k[0] for k in ours)}
            listed = [
                {**p, "quantity_direction": "Short" if p["quantity"] < 0 else "Long"}
                for p in broker.positions()
            ]
            theirs = _livepos.broker_legs(listed, symbols)
            out["positions_match"] = ours == {k: v for k, v in theirs.items() if k[1] >= today}
    except Exception as exc:  # noqa: BLE001 -- the tick is over; what could not be read is the record
        out["read_error"] = f"{type(exc).__name__}: {exc}"[:200]
    return out


# --------------------------------------------------------------------------- status and check
def status(config: dict) -> dict:
    """The keys a paper pair's `--status` has beside a real account's."""
    live = config.get("live") or {}
    return {
        "account_name": _paths.live_login(),
        "stage": live.get("stage"),
        "start_date": live.get("start_date"),
        "arm_exempt": True,
        "deploy_limit": DEPLOY_NOTE,
        "stopped": stopped(),
        "other_stages_held": other_stages_held(),
    }


def _ticks() -> list[dict]:
    path = _paths.live_data_dir() / "ticks.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue  # a line cut short by a crash
    return out


def _minute(at: str) -> int:
    t = datetime.fromisoformat(at)
    return t.hour * 60 + t.minute


def check(config: dict, now: datetime | None = None) -> dict:
    """Did the stage's latest session do what it should? `{pass, fails: [{name, detail}]}`, from the ledger,
    the tick record and the CRITICAL lines. Reads files only."""
    ll = _ll()
    now = now or ll._pl._now_et()
    stage, db_path = _paths.live_stage(), str(_paths.live_db_path())
    out: dict = {"ok": True, "account_name": _paths.live_login(), "stage": stage, "session": None}
    ticks = _ticks()
    if not ticks:
        return {**out, "pass": False, "fails": [{"name": "no_session", "detail": "no tick recorded"}]}
    day = max(t["date"] for t in ticks)
    ticks = [t for t in ticks if t["date"] == day]
    fails: list[dict] = []

    def fail(name: str, detail: Any = None) -> None:
        fails.append({"name": name, "detail": detail})

    # A tick outside the entry window that failed is counted, not judged: before the open there is nothing
    # to price, and one that left a held side unpriced wrote a CRITICAL line, judged below.
    window = _check_window(ticks, day, now, config, fail)
    inside = [t for t in ticks if window is None or window[0] <= _minute(t["at"]) <= window[1]]
    out["failed_outside_window"] = sum(not t["ok"] for t in ticks) - sum(not t["ok"] for t in inside)
    if bad := [t for t in inside if not t["ok"]]:
        fail("tick_failed", f"{len(bad)} tick(s), last: {bad[-1]['error'] or 'see the live log'}")
    if unread := [t["read_error"] for t in inside if t["read_error"]]:
        fail("account_unread", f"{len(unread)} tick(s), last: {unread[-1]}")
    rows = _rows(db_path, "SELECT * FROM ic_trades WHERE trade_date = ? ORDER BY entry_time", (day,))
    entries = [t for t in ticks if t["entry"] or t["reason"]]
    refused = sorted(
        {t["reason"] for t in entries if str(t["reason"]).startswith(("broker_rejected", "order_build"))}
    )
    if any(t["unknown_orders"] for t in ticks):
        fail("unrecorded_order", "Alpaca lists an order of ours that no ledger has")
    if stage == "dry_run":
        if refused:
            fail("not_translated", refused)
        if rows:
            fail("order_sent", [r["ic_order_id"] for r in rows])
        if not any(t["entry"] == "dry_run" for t in entries):
            reasons = sorted({str(t["reason"]) for t in entries})
            out["note"] = f"no order was built; every entry was blocked: {reasons}"
    else:
        _check_trades(rows, ticks, refused, fail)
        if any(t["positions_match"] is False for t in ticks):
            at = [t["at"] for t in ticks if t["positions_match"] is False]
            fail("positions_differ", f"{len(at)} tick(s), first {at[0]}")
        if any(t["orphans"] for t in ticks):
            fail("orphaned_order")
        if _paths.live_db_path().exists() and holds(db_path):
            fail("still_held", "the ledger holds an open condor, a pending order or an unresolved entry")
        if stage == "on":
            start = str((config.get("live") or {}).get("start_date") or "")
            early = _rows(db_path, "SELECT ic_order_id FROM ic_trades WHERE trade_date < ?", (start,))
            if early:
                fail("before_start_date", [r["ic_order_id"] for r in early])
    if waiting := stopped():
        fail("partial_fill", waiting)
    if criticals := ll.criticals_on(day):
        fail("critical", [c["message"] for c in criticals])
    return {**out, "session": day, "ticks": len(ticks), "pass": not fails, "fails": fails}


def _check_window(ticks: list[dict], day: str, now: datetime, config: dict, fail) -> tuple[int, int] | None:
    """The entry window in minutes, after failing the session if ticks did not cover it."""
    params = paper.live_params(config)
    start = params.get("paper_entry_window_start") or params.get("entry_window_start")
    end = params.get("entry_window_end")
    if not start or not end:
        return None
    first, last = paper._time_to_minutes(start), paper._time_to_minutes(end)
    if day == now.strftime("%Y-%m-%d") and _ll()._now_min(now) < last:
        fail("window_not_over", f"the entry window runs to {end}")
        return first, last
    marks = [first, *(m for m in (_minute(t["at"]) for t in ticks) if first <= m <= last), last]
    gap = max(b - a for a, b in zip(marks, marks[1:], strict=False))
    if gap > _ENTRY_TICK_GAP_MINUTES:
        fail("window_not_covered", f"{gap} minutes of {start}-{end} had no tick")
    return first, last


def _check_trades(rows: list[dict], ticks: list[dict], refused: list[str], fail) -> None:
    if refused:
        fail("rejected", refused)
    if not rows and not refused:
        fail("no_entry", sorted({str(t["reason"]) for t in ticks if t["reason"]}))
    limits = {t["ic_order_id"]: t["limit"] for t in ticks if t["entry"] == "placed"}
    for row in rows:
        oid = row["ic_order_id"]
        if row["status"] == "cancelled":
            fail("no_fill", f"{oid}: {row['exit_reason']}")
            continue
        if row["status"] == "pending":
            continue  # `still_held` says so
        # `broker_legs` is a credit summed from the four signed legs and no worse than the limit; the
        # order's own price carries no sign, so it cannot show a debit.
        if row["side_credit_source"] != "broker_legs" and row["exit_reason"] != "partial_fill":
            fail("credit_not_shown", f"{oid}: legs do not add up to the limit {limits.get(oid)}")
        if row["exit_time"] and row["fees_source"] != FEES_SOURCE:
            fail("no_fee", oid)
