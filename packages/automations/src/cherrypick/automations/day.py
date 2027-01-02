"""One session as it happened: what each automation did, what it holds, and what the book made. Read only.

The console's today page asks this rather than working anything out itself. Every figure comes from the
ledger, read read-only, or from the module's own rules:

- **Which automations were due** is the session register (`automations_entries`, one row per automation
  due that day). An automation whose window has not opened yet today is due by its weekdays and start
  (`stream_request.active_arms`), pending until the loop writes its row.
- **Why one did not enter** is the register's last reason. `entries.step` sorts a reason into the step of
  the decision that gave it: a missing input (`data`) is "no data", anything else is the automation's
  own rule saying no. A gate is worded the way the Builder words it (`words.GATES`, filled as
  `ahead.value_gates` fills it), with the value it read, never `gate:change_pct = -0.689...`.
- **Money** is the ledger's, in the suite's layout: entry + exit = gross, gross - fees - settlement -
  slippage = net, at the suite's slippage model. Marks are at the mid, before the cost of closing.
- **A position past its expiry's close that has not settled** (it settles at the posted close, usually
  the next morning) gets an estimate: `engine.settle_position` at the last spot the loop recorded at or
  before the close, the call the loop makes when the close posts, so the fees, the settlement charge and
  the slippage are the engine's own. It is labelled estimated with the spot and minute it used, and it
  is dropped once the ledger holds the settlement.

Each automation holds its own positions, so the per-automation figures add up to the book's.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date

from cherrypick.core import calendar as cal
from cherrypick.core import floortotals

from . import ahead as ahead_mod
from . import daywords as dw
from . import db, engine, enrollment, entries, stream_request
from .feed import entry_window, holds_place
from .paper_loop import RTH_OPEN_MIN, _position
from .paper_loop import close_minute as _close_minute

#: A trail that starts this many minutes after the open reads as a stretch with no prices.
LATE_TRAIL_MIN = 5
DAY_ABBR = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

#: Plain words for the reasons that are not a gate. `{symbol}`, `{first}` and `{value}` are filled in.
REASON_WORDS = {
    "no_spot": "No {symbol} price reached the loop in its window.",
    "no_prev_close": "There was no previous close to read today's move from.",
    "no_chain": "No option chain was recorded for its expiry.",
    "no_fresh_quote": "The quotes were stale throughout its window.",
    "no_fresh_quotes": "The quotes were stale throughout its window.",
    "no_snapshot": "The loop had no snapshot of the market in its window.",
    "no_tick_in_window": "The loop did not run while its window was open.",
    "trail_incomplete": "Its rules read the session from the open; the day's price record began at {first}.",
    "no_volume": "No volume was recorded for the signal it reads.",
    "event_dates_unknown": "The event calendar could not say whether its event falls in reach.",
    "stale_bars": "The daily bars it reads were missing a session.",
    "no_data": "The data it reads was missing.",
    "needs_intraday": "It reads intraday data that was not recorded.",
    "half_day_no_entries": "An early close: no automation enters on a half day.",
    "entered_today": "It had already entered today.",
    "max_open": "It already holds the most positions it may ({value}).",
    "every_days": "Too soon after its last entry.",
    "no_expiry": "No listed expiry matched its expiry rule.",
    "no_far_expiry": "No listed expiry matched its far leg's rule.",
    "one_per_expiry": "It already holds a position on that expiry.",
    "weekday": "It does not enter on this weekday.",
    "off_cycle": "Its cycle has no entry today.",
    "entry_not_due": "Its entry did not fire.",
    "no_breakout": "The price did not break out of its opening range.",
    "unpriced": "The legs did not price.",
    "unrealistic_price": "The structure's mid was one it cannot be worth.",
    "undefined_risk": "The structure's risk was not defined.",
    "size": "It could not size a position within its budget.",
    "group_risk": "Its group's risk cap was full.",
    "group_per_day": "Its group had made the most entries it may in a session ({value}).",
    "group_max_open": "Its group already held the most positions it may ({value}).",
    "group_same_side": "Its group already held a {value} position on {symbol}.",
}


def _hhmm(minute: int | None) -> str | None:
    return None if minute is None else f"{minute // 60:02d}:{minute % 60:02d}"


def _minute_of(ts: str | None) -> int | None:
    """09:30 as 570 from an ISO timestamp, or None."""
    if not ts or len(ts) < 16:
        return None
    return int(ts[11:13]) * 60 + int(ts[14:16])


def _num(v) -> str:
    if isinstance(v, bool) or not isinstance(v, int | float):
        return str(v)
    return (
        f"{v:,.2f}" if abs(v) >= 1000 else f"{v:.2f}".rstrip("0").rstrip(".") if abs(v) < 10 else f"{v:.2f}"
    )


def why_not(arm: dict | None, reason: str | None, detail, symbol: str, outcome: str | None = None) -> dict:
    """{state, step, words, gate?} for a register row that did not enter. A row with no reason is
    pending while it is pending, and a window the loop never ran in once it is not."""
    if reason is None:
        if outcome in (None, "pending"):
            return {"state": "pending", "step": None, "words": "Waiting for its window."}
        reason = "no_tick_in_window"
    value = detail.get("value") if isinstance(detail, dict) else None
    step = entries.step(reason)
    if reason.startswith("gate:"):
        g = dw.gate_reading(arm, reason[len("gate:") :], value)
        if value is None:
            # A gate that could not read its value had no data, whatever the rule says.
            return {
                "state": "no_data",
                "step": "data",
                "words": f"{g['label']} could not be read.",
                "gate": g,
            }
        return {"state": "passed", "step": step, "words": dw.gate_words(g), "gate": g}
    if reason.startswith("strike:"):
        return {"state": "passed", "step": step, "words": f"It could not place leg {reason[7:]}'s strike."}
    if reason.startswith("event:"):
        event = ahead_mod._event_name(reason[6:])
        return {"state": "passed", "step": step, "words": f"It skips sessions with {event}."}
    first = detail.get("first_minute") if isinstance(detail, dict) else None
    text = REASON_WORDS.get(reason, reason.replace("_", " ").capitalize() + ".").format(
        symbol=symbol, first=_hhmm(first) or "later", value=_num(value) if value is not None else ""
    )
    return {"state": "no_data" if step == "data" else "passed", "step": step, "words": text}


def decision_of(arm: dict | None, row: dict) -> dict:
    """What a register row decided (`entries.final` has closed a finished session's): {state, step, words,
    gate?, kind, brief}. The day read, the decisions read and their counts all take it from here."""
    if row.get("outcome") == "entered":
        decision = {"state": "entered", "step": None, "words": None}
    else:
        try:
            detail = json.loads(row.get("detail") or "null")
        except (TypeError, json.JSONDecodeError):
            detail = row.get("detail")
        decision = why_not(arm, row.get("refusal"), detail, row.get("symbol") or "", row.get("outcome"))
        if row.get("outcome") == "pending":
            decision["state"] = "pending"
    decision["kind"] = dw.verdict(decision["state"], row.get("refusal"))
    decision["brief"] = (
        dw.brief(row.get("refusal"), decision)
        if decision["kind"] in ("rule", "unplaced", "no_data")
        else None
    )
    return decision


# --------------------------------------------------------------------------- positions
def _legs(pos: dict) -> list[dict]:
    e = json.loads(pos.get("entry_json") or "{}")
    out = []
    for g in e.get("legs", []):
        out.append(
            {
                "name": g.get("name"),
                "right": g.get("right"),
                "side": g.get("side"),
                "strike": g.get("strike"),
                "expiry": g.get("expiry") or pos.get("expiration"),
                "far": bool(g.get("expiry")),
            }
        )
    return out


def _marks_by_session(conn, position_id: str) -> dict[str, dict]:
    """The last usable mark of each session, {session: mark}."""
    out: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT ts, session_date, spot, mark_value FROM automations_marks "
        "WHERE position_id = ? AND usable = 1 AND mark_value IS NOT NULL ORDER BY ts",
        (position_id,),
    ):
        out[r["session_date"]] = dict(r)
    return out


def last_spot(conn, symbol: str, day: str, through: int | None = None) -> tuple[int, float] | None:
    """The loop's last recorded spot of `day`, at or before minute `through`."""
    trail = db.trail(conn, symbol, day, through=through)
    return trail[-1] if trail else None


def settling_estimate(conn, pos: dict) -> dict | None:
    """What settling `pos` at the last spot recorded at or before its expiry's close would book: the
    engine's own settlement (`engine.settle_position`, on the loop's own reading of the ledger row),
    written nowhere. None without a recorded spot."""
    expiry = date.fromisoformat(pos["expiration"])
    spot = last_spot(conn, pos["symbol"], pos["expiration"], through=_close_minute(expiry))
    if spot is None:
        return None
    minute, price = spot
    trade = engine.settle_position(_position(pos), price, pos["expiration"])
    return {
        "estimated": True,
        "spot": price,
        "minute": minute,
        "time": _hhmm(minute),
        "exit_value": round(trade["gross"] - pos["entry_value"], 2),
        "gross": trade["gross"],
        "fees": trade["fees"],
        "settlement": trade["settlement"],
        "slippage": trade["slippage"]["verdict"],
        "net": trade["net"]["verdict"],
        "floor_settled": floortotals.is_floor(trade),
    }


def next_exit(pos: dict) -> dict:
    """What its dated rules do with a position first, read as `engine.manage` and `engine.exit_step` read
    them, from the rules it was entered under: {session, time, how}. `how` is "close", "roll" (the short is
    bought back and sold again) or "settle", when no dated rule acts before the expiry's close. A profit
    target, a stop, a touch or an event can end it sooner."""
    rules = json.loads(pos.get("exit_json") or "{}")
    entry, expiry = date.fromisoformat(pos["entry_session"]), date.fromisoformat(pos["expiration"])
    found: list[tuple[date, int, str]] = [(expiry, _close_minute(expiry), "settle")]
    by_days_left = None
    if rules.get("close_at_dte") is not None:
        by_days_left = cal.next_trading_day(entry)
        while (expiry - by_days_left).days > rules["close_at_dte"]:
            by_days_left = cal.next_trading_day(by_days_left)
        found.append(_rolls_or_closes(pos, rules, "dte", by_days_left, RTH_OPEN_MIN))
    # The engine reads the days-left rule first, so once that is due the clock before expiry is never read.
    if rules.get("close_before_expiry_min") is not None and (by_days_left is None or by_days_left > expiry):
        at = _close_minute(expiry) - int(rules["close_before_expiry_min"])
        found.append(_rolls_or_closes(pos, rules, "time", expiry, at))
    if rules.get("hold_sessions"):
        day = entry
        for _ in range(int(rules["hold_sessions"])):
            day = cal.next_trading_day(day)
        found.append((day, _close_minute(day) - engine.HOLD_CLOSE_MIN, "close"))
    day, minute, how = min(found, key=lambda f: f[:2])
    return {"session": day.isoformat(), "time": _hhmm(minute), "how": how}


def _rolls_or_closes(pos: dict, rules: dict, kind: str, day: date, minute: int) -> tuple[date, int, str]:
    """What a dated exit of this kind due at `minute` of `day` does, (day, minute, how). It rolls only where
    the rules name it and the long still has more than `far_min_dte` days left. A short is not rolled on an
    early close: it waits for the next session, and on the near expiry's own it closes the whole trade in
    the last `engine.HOLD_CLOSE_MIN` minutes."""
    roll = rules.get("roll") or {}
    if kind not in (roll.get("on") or []):
        return day, minute, "close"
    far = min((g["expiry"] for g in _legs(pos) if g["far"]), default=None)
    while True:
        if far is not None and (date.fromisoformat(far) - day).days <= roll.get("far_min_dte", 0):
            return day, minute, "close"
        if not cal.is_early_close(day):
            return day, minute, "roll"
        if day.isoformat() >= pos["expiration"]:
            return day, max(minute, _close_minute(day) - engine.HOLD_CLOSE_MIN), "close"
        day = cal.next_trading_day(day)


def position_view(conn, pos: dict, session: str, *, session_over: bool) -> dict:
    """One position as it stood at the end of `session`."""
    marks = _marks_by_session(conn, pos["position_id"])
    mark = marks.get(session)
    before = [s for s in marks if s < session]
    prior = marks[max(before)] if before and pos["entry_session"] < session else None
    closed_today = pos["status"] == "closed" and pos.get("exit_session") == session
    still_open = pos["status"] == "open" or (pos.get("exit_session") or "") > session
    expired = pos["expiration"] < session or (pos["expiration"] == session and session_over)
    view = {
        "position_id": pos["position_id"],
        "symbol": pos["symbol"],
        "entry_session": pos["entry_session"],
        "entry_time": _hhmm(pos.get("entry_minute")),
        "entry_minute": pos.get("entry_minute"),
        "entry_spot": pos.get("entry_spot"),
        "expiration": pos["expiration"],
        "quantity": pos["quantity"],
        "legs": _legs(pos),
        "entry_mid": pos["entry_mid"],
        "entry_value": pos["entry_value"],
        "entry_fees": pos.get("entry_fees"),
        "entry_slippage": pos.get("entry_slippage"),
        "next_exit": None,
        "mark": None,
        "change_today": None,
        "unrealized": None,
        "settling": None,
        "exit": None,
    }
    if closed_today:
        view["exit"] = {
            "reason": pos.get("exit_reason"),
            "session": pos.get("exit_session"),
            "time": _hhmm(pos.get("exit_minute")),
            "settle_price": pos.get("settle_price"),
            "exit_value": pos.get("exit_value"),
            "gross": pos.get("gross_pnl"),
            "fees": pos.get("fees"),
            "settlement": pos.get("settlement"),
            "slippage": pos.get("slippage"),
            "net": pos.get("net_pnl"),
            # Settled with a far leg at its floor: its net is that floor, not a measured close (#1686).
            "floor_settled": floortotals.is_floor(pos),
            # Every way this close was modeled rather than measured, the floor among them (`KINDS`).
            "modeled": floortotals.kinds(pos),
        }
        view["state"] = "settled" if pos.get("exit_reason") == "settlement" else "closed"
        return view
    if mark is not None:
        unreal = round(pos["entry_value"] + mark["mark_value"], 2)
        view["mark"] = {
            "time": _hhmm(_minute_of(mark["ts"])),
            "value": mark["mark_value"],
            "spot": mark["spot"],
        }
        # The change since entry for a position entered this session, since the previous session's last
        # mark otherwise; none when that session left no usable mark, rather than the whole open P&L.
        if pos["entry_session"] == session:
            base = 0.0
        else:
            base = None if prior is None else pos["entry_value"] + prior["mark_value"]
        view["unrealized"] = unreal
        view["change_today"] = None if base is None else round(unreal - base, 2)
    if still_open and expired:
        view["state"] = "settling"
        view["settling"] = settling_estimate(conn, pos)
    else:
        view["state"] = "entered" if pos["entry_session"] == session else "held"
        view["next_exit"] = next_exit(pos)
    return view


# --------------------------------------------------------------------------- the day
def sessions(conn) -> list[str]:
    """Every session the ledger holds something for: a register row, an entry, an exit or a trail."""
    rows = conn.execute(
        "SELECT entry_session AS s FROM automations_entries "
        "UNION SELECT entry_session FROM automations_positions "
        "UNION SELECT exit_session FROM automations_positions WHERE exit_session IS NOT NULL "
        "UNION SELECT trade_date FROM automations_trail"
    ).fetchall()
    return sorted({r[0] for r in rows if r[0]})


def _path(conn, symbol: str, day: str) -> dict | None:
    close = _close_minute(date.fromisoformat(day))
    pts = [(m, s) for m, s in db.trail(conn, symbol, day, through=close) if m >= RTH_OPEN_MIN]
    if not pts:
        return None
    spots = [s for _, s in pts]
    first = pts[0][0]
    return {
        "open_minute": RTH_OPEN_MIN,
        "close_minute": close,
        "points": [[m, s] for m, s in pts],
        "first": {"minute": first, "time": _hhmm(first), "spot": pts[0][1]},
        "last": {"minute": pts[-1][0], "time": _hhmm(pts[-1][0]), "spot": pts[-1][1]},
        "low": min(spots),
        "high": max(spots),
        "gap": (
            {"from": _hhmm(RTH_OPEN_MIN), "to": _hhmm(first), "from_minute": RTH_OPEN_MIN, "to_minute": first}
            if first > RTH_OPEN_MIN + LATE_TRAIL_MIN
            else None
        ),
    }


def _checks(conn, session: str) -> dict[tuple[str, str], int]:
    """How many ticks gave each refusal of the session, {(automation, reason): ticks}."""
    return {
        (r["arm"], r["reason"]): int(r["occurrences"])
        for r in conn.execute(
            "SELECT arm, reason, occurrences FROM automations_decisions WHERE trade_date = ? "
            "AND mode = 'entry' AND accepted = 0",
            (session,),
        )
    }


def _window_words(arm: dict | None) -> str | None:
    """The automation's entry window by its own rule ("12:20–12:24"). The journal's timestamps are the
    loop's wall clock, not the tick's minute, so they are not read for it."""
    if arm is None:
        return None
    try:
        a, b = entry_window(arm)
    except (KeyError, ValueError):
        return None
    return f"{_hhmm(a)}–{_hhmm(b)}"


def _money(views: list[dict]) -> dict:
    """Realized, settling, change today and unrealized over `views`; None where none has the figure.

    Beside them, the closes and settling estimates at a floor (`floortotals`), counted, and the realized
    net without the floor closes (`realized_priced`: None when no measured close is among them), and
    the realized closes by modeled kind (`realized_modeled`, only the kinds with one). The whole realized
    net stays the figure; a settling estimate is counted only, and only as a floor: its own `estimated`
    says it is an estimate, not a close on a stand-in quote.
    """

    def total(pick):
        vals = [x for x in map(pick, views) if x is not None]
        return round(sum(vals), 2) if vals else None

    def held(v):
        return v["state"] in ("entered", "held")

    exits = [v["exit"] for v in views if v["exit"] is not None and v["exit"].get("net") is not None]
    # The exit's own kinds, as the ledger row named them, decide the counts.
    closed = floortotals.totals([dict.fromkeys(e["modeled"], True) | e for e in exits], lambda e: e["net"])
    return {
        "realized": total(lambda v: (v["exit"] or {}).get("net")),
        "settling": total(lambda v: (v["settling"] or {}).get("net")),
        "change": total(lambda v: v["change_today"] if held(v) else None),
        "unrealized": total(lambda v: v["unrealized"] if held(v) else None),
        "realized_floor": closed["floor_settled"],
        "realized_priced": None if closed["net_priced"] is None else round(closed["net_priced"], 2),
        "realized_modeled": {k: c for k, c in closed["modeled"].items() if c},
        # Trades held whose change today is not known: a total without them says so.
        "unmarked": sum(1 for v in views if held(v) and v["change_today"] is None),
        "settling_floor": sum(
            1 for v in views if v["settling"] is not None and floortotals.is_floor(v["settling"])
        ),
    }


def _book(views: list[dict], *, session_over: bool) -> dict:
    """The book's totals. Once the session is over, its realized net is a true zero when nothing
    closed or settled: the book booked nothing, which is a figure, not a missing one. Before then it
    stays None (a close may still come). Each automation's own row keeps None, as it states no close
    of its own."""
    book = _money(views)
    if book["realized"] is None and session_over:
        book["realized"] = 0.0
    return book


def _card_state(decision_state: str | None, views: list[dict]) -> str:
    """One word for the card: the most telling of its positions' states, else its decision's."""
    for s in ("settling", "settled", "closed", "entered", "held"):
        if any(v["state"] == s for v in views):
            return s
    return decision_state or "held"


def _weekdays(arm: dict) -> str:
    return ", ".join(DAY_ABBR[d] for d in sorted(arm.get("weekdays") or []))


def _why_not_due(arm: dict, day: date) -> str:
    """Why an automation that is switched on was not due on `day`."""
    if not enrollment.joins(arm, day):
        return f"starts {arm['start']}"
    if day.weekday() not in (arm.get("weekdays") or []):
        days = sorted(arm.get("weekdays") or [])
        named = " and ".join(ahead_mod.DAY_NAMES[d] for d in days) if len(days) <= 2 else _weekdays(arm)
        return f"enters on {named or 'no day'}"
    if not engine.on_cycle(arm, day):
        return "enters once a week, on another day"
    return "not due on this record"


_ENDS = {
    "close": "Closes its {entry} position.",
    "roll": "Rolls the short of its {entry} position.",
    "settle": "Expires; settles at the close.",
}


def _items(day: date, open_now: list[dict], due: dict, *, now: int | None = None) -> list[dict]:
    """What is still to come on `day`, in order: what its dated rules end, then who may enter. A rule whose
    time has passed while its trade is still open stays on the list: it is waiting for prices. An early close
    enters nobody.

    `holds` is what an automation will hold when its window opens, as the engine counts it
    (`feed.holds_place`): a trade expiring that day is not counted, nor one a dated rule closes by then. A
    close already due at `now`, on a running session, is still waiting, so its trade still holds its place.
    `full` says it then holds the most it may."""
    items: list[dict] = []
    closes: dict[str, str] = {}
    iso = day.isoformat()
    for p in open_now:
        end = next_exit(p)
        # A rule whose day has passed is still waiting to act, so it acts at the next open.
        if end["session"] > iso or p["expiration"] < iso:
            continue
        time = end["time"] if end["session"] == iso else _hhmm(RTH_OPEN_MIN)
        if end["how"] == "close" and (now is None or time > _hhmm(now)):
            closes[p["position_id"]] = time
        items.append(
            {
                "time": time,
                "name": p["arm"],
                "kind": "closes",
                "how": end["how"],
                "entry_session": p["entry_session"],
                "words": _ENDS[end["how"]].format(entry=p["entry_session"]),
            }
        )
    if cal.is_early_close(day):
        items.append(
            {"time": None, "name": "", "kind": "half_day", "words": "An early close: no automation enters."}
        )
        due = {}
    for name, arm in sorted(due.items()):
        try:
            at = _hhmm(entry_window(arm)[0])
        except (KeyError, ValueError):
            at = None
        rules = [g["effect"] for g in ahead_mod.value_gates(arm) if g.get("effect")]
        holds = sum(
            1
            for p in open_now
            if p["arm"] == name
            and holds_place(p, day)
            and not (at is not None and closes.get(p["position_id"], "99:99") <= at)
        )
        most = (arm.get("limits") or {}).get("max_open")
        items.append(
            {
                "time": at,
                "name": name,
                "kind": "due",
                "words": " ".join(rules) if rules else "Due: it has no filter to pass.",
                "rules": dw.rules(arm),
                "holds": holds,
                "max_open": most,
                "full": most is not None and holds >= most,
            }
        )
    items.sort(key=lambda i: (i["time"] or "99:99", i["kind"] != "closes", i["name"]))
    return items


def _next_session(arms: dict, session: date, open_after: list[dict]) -> dict:
    nxt = cal.next_trading_day(session)
    settles = [
        {
            "time": "morning",
            "name": p["arm"],
            "kind": "settles",
            "entry_session": p["entry_session"],
            "words": "Settles at the posted close.",
        }
        for p in sorted(open_after, key=lambda p: p["arm"])
        if p["expiration"] <= session.isoformat()
    ]
    items = settles + _items(nxt, open_after, stream_request.active_arms(arms, nxt))
    return {"session": nxt.isoformat(), "weekday": DAY_ABBR[nxt.weekday()], "items": items}


def read(arms: dict[str, dict], conn, *, session: str | None, today: date, now_minute: int) -> dict:
    """The day `session` (default: today when it is a session the ledger knows, else the latest)."""
    known = sessions(conn)
    t = today.isoformat()
    latest = t if (t in known or cal.is_trading_day(today)) else (known[-1] if known else t)
    session = session or latest
    day = date.fromisoformat(session)
    is_today = day == today
    session_over = day < today or (is_today and now_minute >= _close_minute(day))

    register = {
        r["arm"]: r
        for r in entries.final(db.entries(conn, session=session), today=today, now_minute=now_minute)
    }
    checks = _checks(conn, session)
    due = dict(register)
    if is_today and cal.is_trading_day(day) and not cal.is_early_close(day):
        # Due today by weekday with no register row yet: pending while its window is still to come,
        # and once the window or the session is over, a window the loop never ran in.
        for name, arm in stream_request.active_arms(arms, day).items():
            try:
                last = entry_window(arm)[1]
            except (KeyError, ValueError):
                last = _close_minute(day)
            over = session_over or now_minute > last
            due.setdefault(
                name,
                {
                    "arm": name,
                    "symbol": arm["symbol"],
                    "outcome": "missed" if over else "pending",
                    "refusal": "no_tick_in_window" if over else None,
                },
            )

    involved = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM automations_positions "
            "WHERE entry_session <= ? AND (status = 'open' OR exit_session >= ?)",
            (session, session),
        )
    ]
    by_arm: dict[str, list[dict]] = {}
    for p in involved:
        by_arm.setdefault(p["arm"], []).append(position_view(conn, p, session, session_over=session_over))

    cards = []
    for name in sorted(set(due) | set(by_arm)):
        arm = arms.get(name)
        views = by_arm.get(name, [])
        row = due.get(name)
        decision = None
        if row is not None:
            decision = decision_of(arm, row)
            decision["window"] = _window_words(arm)
            decision["checks"] = (
                checks.get((name, row.get("refusal") or "")) if decision["state"] != "entered" else None
            )
        money = _money(views)
        cards.append(
            {
                "name": name,
                "symbol": (arm or {}).get("symbol")
                or (row or {}).get("symbol")
                or (views[0]["symbol"] if views else None),
                "group": (arm or {}).get("group"),
                "structure": dw.structure((arm or {}).get("legs") or []),
                "max_open": ((arm or {}).get("limits") or {}).get("max_open"),
                "open": sum(1 for v in views if v["state"] in ("entered", "held")),
                "rules": dw.rules(
                    arm,
                    row.get("refusal") if decision and decision["state"] == "passed" else None,
                    ((decision or {}).get("gate") or {}).get("value"),
                ),
                "due": row is not None,
                "state": _card_state(decision["state"] if decision else None, views),
                "decision": decision,
                "positions": views,
                **money,
            }
        )

    order = ("settling", "settled", "closed", "entered", "held", "pending", "no_data", "passed")
    cards.sort(key=lambda c: (order.index(c["state"]) if c["state"] in order else len(order), c["name"]))
    in_cards = {c["name"] for c in cards}
    on = {n: a for n, a in arms.items() if a.get("enabled", True) and not a.get("retired")}
    not_due = [
        {"name": n, "weekdays": _weekdays(a), "why": _why_not_due(a, day)}
        for n, a in sorted(on.items())
        if n not in in_cards
    ]
    off = sum(1 for a in arms.values() if not a.get("enabled", True) and not a.get("retired"))
    retired = sum(1 for a in arms.values() if a.get("retired"))

    all_views = [v for c in cards for v in c["positions"]]
    decided = Counter((c["decision"] or {}).get("state") for c in cards if c["due"])
    kinds = Counter(c["decision"]["kind"] for c in cards if c["decision"])
    held = Counter(v["state"] for v in all_views)
    counts = {
        "due": sum(decided.values()),
        **{k: decided[k] for k in ("entered", "passed", "no_data", "pending")},
        # `passed` by why: no room, a rule of its own, or no trade to place.
        **{k: kinds[k] for k in ("full", "rule", "unplaced")},
        **{k: held[k] for k in ("settling", "settled", "closed")},
        "open": held["entered"] + held["held"],
    }
    symbols = sorted({c["symbol"] for c in cards if c["symbol"]})
    open_after = [p for p in involved if p["status"] == "open" or (p.get("exit_session") or "") > session]
    later = None
    if is_today and not session_over and cal.is_trading_day(day):
        waiting = {c["name"] for c in cards if (c["decision"] or {}).get("state") == "pending"}
        later = {
            "session": session,
            "weekday": DAY_ABBR[day.weekday()],
            "items": _items(day, open_after, {n: arms[n] for n in waiting if n in arms}, now=now_minute),
        }
    return {
        "ok": True,
        "session": session,
        "latest": latest,
        "weekday": DAY_ABBR[day.weekday()],
        "is_today": is_today,
        "session_over": session_over,
        "half_day": cal.is_early_close(day),
        "trading_day": cal.is_trading_day(day),
        "sessions": known,
        "previous": max((s for s in known if s < session), default=None),
        "next": min((s for s in known if s > session), default=None),
        "paths": {s: _path(conn, s, session) for s in symbols},
        "cards": cards,
        "not_due": not_due,
        "off": off,
        "retired": retired,
        "counts": counts,
        "book": _book(all_views, session_over=session_over),
        "later": later,
        "ahead": _next_session(arms, day, open_after),
    }
