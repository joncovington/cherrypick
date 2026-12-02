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
from datetime import date

from cherrypick.core import calendar as cal

from . import ahead as ahead_mod
from . import engine, entries, stream_request, words
from .feed import entry_window

RTH_OPEN_MIN = 9 * 60 + 30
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
    "entry_not_due": "Its entry did not fire.",
    "no_breakout": "The price did not break out of its opening range.",
    "unpriced": "The legs did not price.",
    "unrealistic_price": "The structure's mid was one it cannot be worth.",
    "undefined_risk": "The structure's risk was not defined.",
    "size": "It could not size a position within its budget.",
    "group_risk": "Its group's risk cap was full.",
}


def _hhmm(minute: int | None) -> str | None:
    return None if minute is None else f"{minute // 60:02d}:{minute % 60:02d}"


def _minute_of(ts: str | None) -> int | None:
    """09:30 as 570 from an ISO timestamp, or None."""
    if not ts or len(ts) < 16:
        return None
    return int(ts[11:13]) * 60 + int(ts[14:16])


def _close_minute(day: date) -> int:
    h, m = cal.session_close_hhmm(day).split(":")
    return int(h) * 60 + int(m)


def _unit(sentence: str) -> str:
    return "%" if "{range}%" in sentence else ""


def _num(v) -> str:
    if isinstance(v, bool) or not isinstance(v, int | float):
        return str(v)
    return (
        f"{v:,.2f}" if abs(v) >= 1000 else f"{v:.2f}".rstrip("0").rstrip(".") if abs(v) < 10 else f"{v:.2f}"
    )


def gate_words(arm: dict | None, gate: str, value) -> dict:
    """A gate that said no, in the Builder's words: its label, what it read and the rule it holds."""
    w = words.GATES.get(gate, {})
    spec = next((g for g in (arm or {}).get("gates", []) if g.get("gate") == gate), None)
    rule = None
    if spec is not None and "sentence" in w:
        rule = f"It enters only when {ahead_mod._fill(w['sentence'], spec)}."
    label = w.get("label", gate.replace("_", " "))
    read = (
        None
        if value is None or isinstance(value, dict | list)
        else f"{_num(value)}{_unit(w.get('sentence', ''))}"
    )
    return {"gate": gate, "label": label, "value": value, "read": read, "rule": rule}


def why_not(arm: dict | None, reason: str | None, detail, symbol: str) -> dict:
    """{state, step, words, gate?} for a register row that did not enter."""
    if reason is None:
        return {"state": "pending", "step": None, "words": "Waiting for its window."}
    value = detail.get("value") if isinstance(detail, dict) else None
    step = entries.step(reason)
    if reason.startswith("gate:"):
        g = gate_words(arm, reason[len("gate:") :], value)
        if value is None:
            # A gate that could not read its value had no data, whatever the rule says.
            return {
                "state": "no_data",
                "step": "data",
                "words": f"{g['label']} could not be read.",
                "gate": g,
            }
        text = f"{g['label']} was {g['read']}." + (f" {g['rule']}" if g["rule"] else "")
        return {"state": "passed", "step": step, "words": text, "gate": g}
    if reason.startswith("strike:"):
        return {"state": "passed", "step": step, "words": f"It could not place leg {reason[7:]}'s strike."}
    if reason.startswith("event:"):
        return {"state": "passed", "step": step, "words": f"It skips sessions with {reason[6:]}."}
    first = detail.get("first_minute") if isinstance(detail, dict) else None
    text = REASON_WORDS.get(reason, reason.replace("_", " ").capitalize() + ".").format(
        symbol=symbol, first=_hhmm(first) or "later", value=_num(value) if value is not None else ""
    )
    return {"state": "no_data" if step == "data" else "passed", "step": step, "words": text}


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
    sql = (
        "SELECT minute, spot FROM automations_trail WHERE symbol = ? AND trade_date = ? AND spot IS NOT NULL"
    )
    args: list = [symbol, day]
    if through is not None:
        sql += " AND minute <= ?"
        args.append(int(through))
    r = conn.execute(sql + " ORDER BY minute DESC LIMIT 1", args).fetchone()
    return None if r is None else (int(r["minute"]), float(r["spot"]))


def settling_estimate(conn, pos: dict) -> dict | None:
    """What settling `pos` at the last spot recorded at or before its expiry's close would book: the
    engine's own settlement (`engine.settle_position`), written nowhere. None without a recorded spot."""
    from .paper_loop import _position  # the loop's own reading of a ledger row as an engine position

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
    }


def _close_time(arm: dict | None, expiration: str) -> str | None:
    """When the automation's exit closes the position on its expiry day, if it says so in minutes."""
    mins = ((arm or {}).get("exit") or {}).get("close_before_expiry_min")
    if mins is None:
        return None
    return _hhmm(_close_minute(date.fromisoformat(expiration)) - int(mins))


def position_view(conn, pos: dict, session: str, arm: dict | None, *, session_over: bool) -> dict:
    """One position as it stood at the end of `session`."""
    marks = _marks_by_session(conn, pos["position_id"])
    mark = marks.get(session)
    before = [s for s in marks if s < session]
    prior = marks[max(before)] if before and pos["entry_session"] < session else None
    closed_today = pos["status"] == "closed" and pos.get("exit_session") == session
    still_open = pos["status"] == "open" or (pos.get("exit_session") or "") > session
    expired = pos["expiration"] <= session and session_over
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
        "closes_at": _close_time(arm, pos["expiration"]),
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
        base = 0.0 if prior is None else pos["entry_value"] + prior["mark_value"]
        view["unrealized"] = unreal
        view["change_today"] = round(unreal - base, 2)
    if still_open and expired:
        view["state"] = "settling"
        view["settling"] = settling_estimate(conn, pos)
    else:
        view["state"] = "entered" if pos["entry_session"] == session else "held"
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
    pts = [
        (int(r["minute"]), float(r["spot"]))
        for r in conn.execute(
            "SELECT minute, spot FROM automations_trail "
            "WHERE symbol = ? AND trade_date = ? AND spot IS NOT NULL ORDER BY minute",
            (symbol, day),
        )
    ]
    close = _close_minute(date.fromisoformat(day))
    pts = [(m, s) for m, s in pts if RTH_OPEN_MIN <= m <= close]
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


def _decision_times(conn, session: str) -> dict[str, dict]:
    """Each refused automation's last refusal of the session: its reason, how often and when."""
    out: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT arm, reason, occurrences, first_ts, last_ts FROM automations_decisions WHERE trade_date = ? "
        "AND mode = 'entry' AND accepted = 0 ORDER BY last_ts",
        (session,),
    ):
        out[r["arm"]] = dict(r)
    return out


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
    def total(key, pick):
        vals = [pick(v) for v in views if pick(v) is not None]
        return round(sum(vals), 2) if vals else None

    return {
        "realized": total("realized", lambda v: (v["exit"] or {}).get("net")),
        "settling": total("settling", lambda v: (v["settling"] or {}).get("net")),
        "change": total("change", lambda v: v["change_today"] if v["state"] in ("entered", "held") else None),
        "unrealized": total(
            "unrealized", lambda v: v["unrealized"] if v["state"] in ("entered", "held") else None
        ),
    }


def _card_state(decision_state: str | None, views: list[dict]) -> str:
    """One word for the card: the most telling of its positions' states, else its decision's."""
    for s in ("settling", "settled", "closed", "entered", "held"):
        if any(v["state"] == s for v in views):
            return s
    return decision_state or "held"


def _weekdays(arm: dict) -> str:
    return ", ".join(DAY_ABBR[d] for d in sorted(arm.get("weekdays") or []))


def _next_session(arms: dict, conn, session: date, open_after: list[dict]) -> dict:
    nxt = cal.next_trading_day(session)
    items: list[dict] = []
    for p in open_after:
        if p["expiration"] <= session.isoformat():
            items.append(
                {
                    "time": "morning",
                    "name": p["arm"],
                    "kind": "settles",
                    "words": "Settles at the posted close.",
                }
            )
    for p in open_after:
        if p["expiration"] == nxt.isoformat():
            at = _close_time(arms.get(p["arm"]), p["expiration"])
            items.append(
                {
                    "time": at or _hhmm(_close_minute(nxt)),
                    "name": p["arm"],
                    "kind": "closes",
                    "words": f"Closes its {p['entry_session']} position."
                    if at
                    else "Expires; settles at the close.",
                }
            )
    held = {}
    for p in open_after:
        held[p["arm"]] = held.get(p["arm"], 0) + 1
    for name, arm in sorted(stream_request.active_arms(arms, nxt).items()):
        try:
            first, _ = entry_window(arm)
            at = _hhmm(first)
        except (KeyError, ValueError):
            at = None
        rules = [g["effect"] for g in ahead_mod.value_gates(arm) if g.get("effect")]
        limit = (arm.get("limits") or {}).get("max_open")
        items.append(
            {
                "time": at,
                "name": name,
                "kind": "due",
                "words": " ".join(rules) if rules else "Due: it has no filter to pass.",
                "holds": held.get(name, 0),
                "max_open": limit,
            }
        )
    order = {"morning": -1}
    items.sort(
        key=lambda i: (order.get(i["time"] or "", 0), i["time"] or "99:99", i["kind"] != "closes", i["name"])
    )
    return {"session": nxt.isoformat(), "weekday": DAY_ABBR[nxt.weekday()], "items": items}


def read(arms: dict[str, dict], conn, *, session: str | None, today: date, now_minute: int) -> dict:
    """The day `session` (default: today when it is a session the ledger knows, else the latest)."""
    known = sessions(conn)
    if session is None:
        t = today.isoformat()
        session = t if (t in known or cal.is_trading_day(today)) else (known[-1] if known else t)
    day = date.fromisoformat(session)
    is_today = day == today
    session_over = day < today or (is_today and now_minute >= _close_minute(day))

    register = {
        r["arm"]: dict(r)
        for r in conn.execute("SELECT * FROM automations_entries WHERE entry_session = ?", (session,))
    }
    refused = _decision_times(conn, session)
    due = dict(register)
    if is_today:
        for name, arm in stream_request.active_arms(arms, day).items():
            due.setdefault(
                name, {"arm": name, "symbol": arm["symbol"], "outcome": "pending", "refusal": None}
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
        by_arm.setdefault(p["arm"], []).append(
            position_view(conn, p, session, arms.get(p["arm"]), session_over=session_over)
        )

    cards = []
    for name in sorted(set(due) | set(by_arm)):
        arm = arms.get(name)
        views = by_arm.get(name, [])
        row = due.get(name)
        decision = None
        if row is not None:
            if row.get("outcome") == "entered":
                decision = {"state": "entered", "step": None, "words": None}
            elif row.get("outcome") == "pending" and row.get("refusal") is None:
                decision = why_not(arm, None, None, row.get("symbol") or "")
            else:
                try:
                    detail = json.loads(row.get("detail") or "null")
                except (TypeError, json.JSONDecodeError):
                    detail = row.get("detail")
                decision = why_not(arm, row.get("refusal"), detail, row.get("symbol") or "")
                if row.get("outcome") == "pending":
                    decision["state"] = "pending"
            r = refused.get(name)
            decision["window"] = _window_words(arm)
            decision["checks"] = r["occurrences"] if r and decision["state"] != "entered" else None
        money = _money(views)
        cards.append(
            {
                "name": name,
                "symbol": (arm or {}).get("symbol")
                or (row or {}).get("symbol")
                or (views[0]["symbol"] if views else None),
                "group": (arm or {}).get("group"),
                "due": row is not None,
                "state": _card_state(decision["state"] if decision else None, views),
                "decision": decision,
                "positions": views,
                **money,
            }
        )

    rank = {
        "settling": 0,
        "settled": 1,
        "closed": 2,
        "entered": 3,
        "held": 4,
        "pending": 5,
        "no_data": 6,
        "passed": 7,
    }
    cards.sort(key=lambda c: (rank.get(c["state"], 9), c["name"]))
    in_cards = {c["name"] for c in cards}
    on = {n: a for n, a in arms.items() if a.get("enabled", True) and not a.get("retired")}
    not_due = [
        {"name": n, "weekdays": _weekdays(a), "holding": n in by_arm}
        for n, a in sorted(on.items())
        if n not in in_cards
    ]
    off = sum(1 for a in arms.values() if not a.get("enabled", True) and not a.get("retired"))
    retired = sum(1 for a in arms.values() if a.get("retired"))

    states = [c["state"] for c in cards]
    decided = [c for c in cards if c["due"]]
    counts = {
        "due": len(decided),
        "entered": sum(1 for c in decided if (c["decision"] or {}).get("state") == "entered"),
        "passed": sum(1 for c in decided if (c["decision"] or {}).get("state") == "passed"),
        "no_data": sum(1 for c in decided if (c["decision"] or {}).get("state") == "no_data"),
        "pending": sum(1 for c in decided if (c["decision"] or {}).get("state") == "pending"),
        "settling": sum(1 for c in cards for v in c["positions"] if v["state"] == "settling"),
        "settled": sum(1 for c in cards for v in c["positions"] if v["state"] == "settled"),
        "closed": sum(1 for c in cards for v in c["positions"] if v["state"] == "closed"),
        "open": sum(1 for c in cards for v in c["positions"] if v["state"] in ("entered", "held")),
    }
    all_views = [v for c in cards for v in c["positions"]]
    symbols = sorted({c["symbol"] for c in cards if c["symbol"]})
    open_after = [p for p in involved if p["status"] == "open" or (p.get("exit_session") or "") > session]
    return {
        "ok": True,
        "session": session,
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
        "book": _money(all_views),
        "states": sorted(set(states)),
        "ahead": _next_session(arms, conn, day, open_after),
    }
