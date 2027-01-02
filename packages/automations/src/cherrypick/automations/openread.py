"""Everything the automations hold now: what it is worth, where each price stands against the strikes, what
would end each trade and the most they can lose. Read only, for the console's positions page.

Every figure is the ledger's, read read-only, or the module's own rule over it:

- **Open** is an open position whose expiry's close has not passed. One past it waits for its settlement
  price, and is listed in `expired` and counted in nothing else (`day.settling_estimate` estimates it).
- **Since it opened** is the entry plus the last usable mark, at the mid, as the day read has it. **Net** is
  that less the entry's fees and slippage, both already spent. What closing would cost is not known until
  it closes, so it is in neither.
- **The mark** is the position's last usable one, whatever session it is from, with its session beside it:
  before the open, the last session's prices are still the last there are. One well behind the newest mark of
  them all is `older`, so a net on a stale price says so. A position with no usable mark is
  left out of every money total and counted in `unpriced`; what it can lose is known, so that counts it.
- **A rolled position** (`rolled_from`) starts at its roll: its entry is the long it kept, at its mid then,
  and the short sold beside it. What it made before belongs to the cycles closed before it.
- **The price** is one per symbol, the newest any of its open positions was marked with, so the rows of one
  symbol agree.
- **What would end it** is the rules it was entered under (`exit_json`), in the measure `engine.manage`
  reads: a target or a stop is a move since it opened, before any cost.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from cherrypick.core import calendar as cal

from . import ahead as ahead_mod
from . import day as day_mod
from . import engine, words
from .paper_loop import RTH_OPEN_MIN, _position
from .paper_loop import close_minute as _close_minute

#: A dated rule this many minutes past its time, with the trade still open, is waiting for something.
LATE_MIN = 15

#: This many marks missed in a row is a stretch without prices, not a slow tick.
MISSED_MARKS = 3


def _minute(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def _sum(values) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals), 2) if vals else None


def _marks(conn, position_id: str) -> list[dict]:
    """Every mark of the position in order, the refused ones with no value."""
    return [
        {
            "session": r["session_date"],
            "minute": day_mod._minute_of(r["ts"]),
            "spot": r["spot"],
            "value": r["mark_value"] if r["usable"] else None,
        }
        for r in conn.execute(
            "SELECT ts, session_date, usable, spot, mark_value FROM automations_marks "
            "WHERE position_id = ? ORDER BY ts",
            (position_id,),
        )
    ]


def _path(pos: dict, marks: list[dict], costs: float, gap: float, end: dict | None = None) -> dict:
    """The price and the net at each mark since the entry: `points` is [session's place in `sessions`, minute,
    spot, net], the net None where the mark was refused. Every trading day from the entry to the last mark has
    its place, so one the loop missed is a space and not a jump. `end` is how a closed trade finished,
    {session, minute, spot, net}: the last point, with its booked net."""
    start = date.fromisoformat(pos["entry_session"])
    over = [end["session"]] if end else []
    last = date.fromisoformat(max([m["session"] for m in marks] + over, default=pos["entry_session"]))
    days = [start]
    while days[-1] < last:
        days.append(cal.next_trading_day(days[-1]))
    at = {d.isoformat(): i for i, d in enumerate(days)}
    points = []
    if pos.get("entry_minute") is not None and pos.get("entry_spot") is not None:
        points.append([0, pos["entry_minute"], pos["entry_spot"], round(-costs, 2)])
    for m in marks:
        if m["session"] not in at or m["minute"] is None:
            continue
        net = None if m["value"] is None else round(pos["entry_value"] + m["value"] - costs, 2)
        points.append([at[m["session"]], m["minute"], m["spot"], net])
    if end and end["session"] in at:
        points.append([at[end["session"]], end["minute"], end["spot"], end["net"]])
    return {
        "open_minute": RTH_OPEN_MIN,
        "gap_minutes": gap,
        "sessions": [{"session": d.isoformat(), "close_minute": _close_minute(d)} for d in days],
        "points": points,
    }


def nearest_sold(legs: list[dict], spot: float | None) -> dict | None:
    """The sold strike the price is nearest to passing, or furthest past: how far in percent of the price,
    negative once it is past. None with nothing sold or no price."""
    if not spot:
        return None
    found = [
        (((spot - g["strike"]) if g["right"] == "P" else (g["strike"] - spot)) / spot * 100, g)
        for g in legs
        if (g["side"] or 0) < 0 and g["strike"] is not None and g["right"] in ("P", "C")
    ]
    if not found:
        return None
    pct, g = min(found, key=lambda f: f[0])
    return {"right": g["right"], "strike": g["strike"], "pct": round(pct, 2), "past": pct < 0}


def _level(kind: str, found: list[tuple[float, str]]) -> dict:
    """The target or the stop it reaches first, {kind, at, basis}; `at` None where its rules set none."""
    if not found:
        return {"kind": kind, "at": None, "basis": None}
    at, basis = min(found)
    return {"kind": kind, "at": round(at if kind == "target" else -at, 2), "basis": basis}


def ends(pos: dict) -> list[dict]:
    """What can end the position sooner than its dated rule: the profit target and the stop, always, and each
    other rule it carries. A rule that can never fire on it (a debit rule on a credit trade) is left out."""
    rules = json.loads(pos.get("exit_json") or "{}")
    entry = _position(pos).entry
    paid = -pos["entry_value"]
    number = ahead_mod.number
    full = entry.max_profit * engine.pricing.MULTIPLIER * entry.quantity if entry.max_profit else None
    target, stop = [], []
    if rules.get("profit_target_pct") and full:
        p = rules["profit_target_pct"]
        target.append((p / 100 * full, f"{number(p)}% of the most it can make"))
    if rules.get("profit_debit_pct") and paid > 0:
        p = rules["profit_debit_pct"]
        target.append((p / 100 * paid, f"{number(p)}% of the debit"))
    if rules.get("profit_dollars"):
        target.append((rules["profit_dollars"], "a set amount"))
    if rules.get("stop_credit_multiple") and paid < 0:
        m = rules["stop_credit_multiple"]
        stop.append((m * -paid, f"{number(m)}× the credit"))
    if rules.get("stop_debit_pct") and paid > 0:
        p = rules["stop_debit_pct"]
        stop.append((p / 100 * paid, f"{number(p)}% of the debit"))
    if rules.get("stop_dollars"):
        stop.append((rules["stop_dollars"], "a set amount"))
    out = [_level("target", target), _level("stop", stop)]

    def other(key: str, said: str) -> None:
        out.append({"kind": "other", "label": words.EXITS[key]["label"], "said": said})

    trail = engine._trail_dollars(rules.get("trailing_stop"), entry)
    if trail:
        gives, after = trail
        other("trailing_stop", f"gives back ${gives:,.2f}" + (f" once up ${after:,.2f}" if after else ""))
    touch = rules.get("touch")
    if touch and pos.get("entry_spot"):
        by = touch.get("pct", touch.get("points"))
        level = pos["entry_spot"] * (1 + by / 100) if "pct" in touch else pos["entry_spot"] + by
        other("touch", f"{pos['symbol']} at {level:,.2f} or {'lower' if by < 0 else 'higher'}")
    if rules.get("delta_limit") is not None:
        other("delta_limit", f"{number(rules['delta_limit'])} either way")
    if rules.get("signal"):
        other("signal", "when it fires")
    avoid = rules.get("avoid_events")
    if avoid:
        names = ", ".join(ahead_mod._event_name(x) for x in avoid.get("labels", []))
        other("avoid_events", names or "a listed event")
    if rules.get("max_spread") is not None:
        other("max_spread", f"waits while wider than ${number(rules['max_spread'])} a share")
    return out


def trade_view(conn, pos: dict, arm: dict | None, *, today: date, now_minute: int, gap: float) -> dict:
    """One open position as it stands now."""
    marks = _marks(conn, pos["position_id"])
    last = next((m for m in reversed(marks) if m["value"] is not None), None)
    fees, slippage = pos.get("entry_fees") or 0.0, pos.get("entry_slippage") or 0.0
    costs = fees + slippage
    path = _path(pos, marks, costs, gap)
    nets = [p[3] for p in path["points"] if p[3] is not None] if last else []
    exit_ = day_mod.next_exit(pos)
    due = date.fromisoformat(exit_["session"])
    since = None if last is None else round(pos["entry_value"] + last["value"], 2)
    return {
        "position_id": pos["position_id"],
        "automation": pos["arm"],
        "group": (arm or {}).get("group"),
        "symbol": pos["symbol"],
        "entry_session": pos["entry_session"],
        "entry_time": day_mod._hhmm(pos.get("entry_minute")),
        "entry_spot": pos.get("entry_spot"),
        "rolled": pos.get("rolled_from") is not None,
        "expiration": pos["expiration"],
        "quantity": pos["quantity"],
        "legs": day_mod._legs(pos),
        "entry_value": pos["entry_value"],
        "entry_fees": fees,
        "entry_slippage": slippage,
        "max_loss": pos.get("capital"),
        "mark": None
        if last is None
        else {"session": last["session"], "time": day_mod._hhmm(last["minute"]), "value": last["value"]},
        "since": since,
        "net": None if since is None else round(since - costs, 2),
        "best": max(nets, default=None),
        "worst": min(nets, default=None),
        "next_exit": {
            **exit_,
            # Its time has come and it is still open: the close or the roll is waiting for a price.
            "overdue": due < today or (due == today and now_minute > _minute(exit_["time"]) + LATE_MIN),
        },
        "closing": pos.get("close_requested_at") is not None,
        "ends": ends(pos),
        "path": path,
    }


def _share(trades: list[dict]) -> dict:
    """What a set of trades can lose and has made: the net over the priced ones, None with none priced."""
    return {
        "open": len(trades),
        "unpriced": sum(1 for t in trades if t["net"] is None),
        "max_loss": _sum(t["max_loss"] for t in trades),
        "net": _sum(t["net"] for t in trades),
    }


def _grouped(trades: list[dict], key) -> dict:
    out: dict = {}
    for t in trades:
        out.setdefault(key(t), []).append(t)
    return out


def _prices(conn, trades: list[dict]) -> dict[str, dict]:
    """One price per symbol: the newest any of its open positions was marked with."""
    out: dict[str, dict] = {}
    for symbol, held in _grouped(trades, lambda t: t["symbol"]).items():
        ids = [t["position_id"] for t in held]
        r = conn.execute(
            "SELECT ts, session_date, spot FROM automations_marks WHERE usable = 1 AND spot IS NOT NULL "
            f"AND position_id IN ({','.join('?' * len(ids))}) ORDER BY ts DESC LIMIT 1",
            ids,
        ).fetchone()
        if r is not None:
            out[symbol] = {
                "spot": r["spot"],
                "session": r["session_date"],
                "time": day_mod._hhmm(day_mod._minute_of(r["ts"])),
            }
    return out


def _behind(mark: dict, newest: tuple[str, str], gap: float) -> bool:
    """Is the mark from an earlier session than the newest, or a stretch behind it in the same one?"""
    session, time = newest
    return mark["session"] < session or _minute(time) - _minute(mark["time"]) > gap


def read(arms: dict[str, dict], conn, *, today: date, now_minute: int, mark_minutes: float = 15) -> dict:
    """Everything held at `now_minute` of `today`, soonest to end first. `mark_minutes` is how often the loop
    marks (`mark_interval_minutes`)."""
    gap = MISSED_MARKS * mark_minutes
    t = today.isoformat()
    over = now_minute >= _close_minute(today)
    held, expired = [], []
    for r in conn.execute("SELECT * FROM automations_positions WHERE status = 'open'"):
        pos = dict(r)
        if pos["expiration"] < t or (pos["expiration"] == t and over):
            expired.append(
                {"automation": pos["arm"], "symbol": pos["symbol"], "expiration": pos["expiration"]}
            )
        else:
            arm = arms.get(pos["arm"])
            held.append(trade_view(conn, pos, arm, today=today, now_minute=now_minute, gap=gap))
    held.sort(
        key=lambda v: (v["next_exit"]["session"], v["next_exit"]["time"], v["entry_session"], v["automation"])
    )
    prices = _prices(conn, held)
    for v in held:
        v["near"] = nearest_sold(v["legs"], (prices.get(v["symbol"]) or {}).get("spot"))

    priced = [v for v in held if v["net"] is not None]
    newest = max(((v["mark"]["session"], v["mark"]["time"]) for v in priced), default=None)
    for v in priced:
        v["mark"]["older"] = _behind(v["mark"], newest, gap)
    total = {
        **_share(held),
        "rolled": sum(1 for v in held if v["rolled"]),
        "past": sum(1 for v in held if v["near"] is not None and v["near"]["past"]),
        "entry_value": _sum(v["entry_value"] for v in priced),
        "worth": _sum(v["mark"]["value"] for v in priced),
        "since": _sum(v["since"] for v in priced),
        "entry_fees": _sum(v["entry_fees"] for v in priced),
        "entry_slippage": _sum(v["entry_slippage"] for v in priced),
    }
    by_automation = [
        {"name": name, "max_open": ((arms.get(name) or {}).get("limits") or {}).get("max_open"), **_share(vs)}
        for name, vs in _grouped(held, lambda v: v["automation"]).items()
    ]
    by_automation.sort(key=lambda a: (-(a["max_loss"] or 0), a["name"]))
    by_day = [
        {
            "session": session,
            "hows": sorted({v["next_exit"]["how"] for v in vs}),
            "automations": list(dict.fromkeys(v["automation"] for v in vs)),
            **_share(vs),
        }
        for session, vs in _grouped(held, lambda v: v["next_exit"]["session"]).items()
    ]
    # The week of the next session to trade: today's while it still trades, else the next one's.
    ref = today if cal.is_trading_day(today) and not over else cal.next_trading_day(today)
    friday = ref + timedelta(days=4 - ref.weekday())
    this = [v for v in held if v["next_exit"]["session"] <= friday.isoformat()]
    return {
        "ok": True,
        "absent": False,
        "today": t,
        "priced": None
        if newest is None
        else {
            "session": newest[0],
            "time": newest[1],
            "older": sum(1 for v in priced if v["mark"]["older"]),
        },
        "trades": held,
        "prices": prices,
        "total": total,
        "by_automation": by_automation,
        "by_day": by_day,
        "week": {
            "next": ref.isocalendar()[:2] != today.isocalendar()[:2],
            "hows": sorted({v["next_exit"]["how"] for v in this}),
            **_share(this),
        },
        "expired": expired,
    }
