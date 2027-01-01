"""What the ladder did and did not do in one session, and every buy it skipped since it began. `cli decisions`
for paper, `cli decisions --live` for live.

A **skipped buy** is a price that reached the step an arm would have bought at, with no lot bought there. It
counts once for each fund on each day, half days left out.

- **Paper** journals one itself, only when the price is at the step (`paper_loop.run_buys`), with the limit
  that stopped it.
- **Live** does not: it journals a limit on every check, wherever the price is, and its plan always runs one
  step past the lot cap. So live's are worked out from the prices the paper loop recorded, against live's own
  steps, and the reason from what live recorded for that minute (`_why`). The day's funds are the ones on
  live's own record (`_day_funds`); a step with no order or lot is priced by the rule as it is now.

The journal folds a repeat into one row: its count, its first and last minute, and the first one's detail.

Read only. The day's fills, levels and limits are the today tab's (`day`).
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime

from cherrypick.core import calendar as _cal
from cherrypick.core import clock as _et
from cherrypick.core.clock import hhmm_to_min

from cherrypick.ladder import arms, live_db, paper_loop, rules, stream_request
from cherrypick.ladder import day as _day

#: Paper's refusals written only with the price at the step.
AT_STEP = ("name_cap_full", "arm_cap_full", "group_cap_full", "dollar_ceiling", "lot_too_small")
#: Live's notes that say nothing about the day: the plan's step past the cap, and the end of the buying hours.
ROUTINE = ("name_cap_full", "after_disarm_at", "before_session_start", "no_fresh_quote")
#: The entry rules whose steps are fixed for a session, so that a skipped buy can be worked out: `chain`'s
#: move with each lot, `close_reset`'s with each close.
FIXED_STEPS = ("session", "once")
#: Checks this many minutes apart or closer are one after the other: the loops run about once a minute.
CHECK_MINUTES = 2.5
#: How long a live fill can take to reach the ledger before a reached step counts as skipped.
FILL_MINUTES = 5
#: Extended trading runs this long past a half day's early close, so to 17:00.
HALF_DAY_AFTER = 4 * 60
CANCEL_ENDS = {
    "after_disarm_at": "day_end",
    "blocked": "stopped",
    "ladder_off": "stopped",
    "over_cap": "full",
    "halted": "stopped",
    "half_day_no_entries": "stopped",
    "drawdown_breaker": "stopped",
    "disarming": "stopped",
    "switched_off": "stopped",
    "terms_changed": "replaced",
    "not_wanted": "replaced",
    "duplicate": "replaced",
}


# --------------------------------------------------------------------------- helpers
def _loads(text: str | None) -> dict:
    try:
        d = json.loads(text) if text else {}
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


#: The step, shares and cents of one of live's client ids (`orders`, which only the trading module imports).
_TERMS = re.compile(r"ldr\.(?:b\.[^.]+\.\d+\.(?P<n>\d+)|s\.[^.]+)\.(?P<shares>\d+)x(?P<cents>\d+)(?:\.|$)")


def _terms(client_id: str | None) -> dict:
    """{n (a buy's step, None for a sell), shares, price} from a client id, or {} for a hand order's."""
    m = _TERMS.match(client_id or "")
    if m is None:
        return {}
    n = m.group("n")
    return {
        "n": None if n is None else int(n),
        "shares": int(m.group("shares")),
        "price": int(m.group("cents")) / 100,
    }


def _code(reason: str | None) -> str:
    """A journal reason without its figures: `settled_cash_short (needs 300, settled 12)` is the first
    word."""
    return re.split(r"[ (:]", reason or "", maxsplit=1)[0]


def _min(ts: str) -> float:
    """Minutes into the day of a stored Eastern stamp."""
    return int(ts[11:13]) * 60 + int(ts[14:16]) + int(ts[17:19] or 0) / 60.0


def _last_minute(hours: dict, day: str) -> int:
    """The minute the day's hours end: on a half day, with its extended trading where that is sooner."""
    end, on = hhmm_to_min(hours["end"], 20 * 60), date.fromisoformat(day)
    if not _cal.is_early_close(on):
        return end
    return min(end, hhmm_to_min(_cal.session_close_hhmm(on), 13 * 60) + HALF_DAY_AFTER)


def _window(hours: dict, day: str) -> tuple[int, int]:
    """The day's hours in minutes, up to now while it runs."""
    start, end = hhmm_to_min(hours["start"], 8 * 60 + 15), _last_minute(hours, day)
    now = _et.now_et()
    if day == now.date().isoformat():
        end = max(start, min(end, now.hour * 60 + now.minute))
    return start, end


def _clock(m: float) -> str:
    return _day._clock(int(m))


def _full_session(d: str) -> bool:
    on = date.fromisoformat(d)
    return _cal.is_trading_day(on) and not _cal.is_early_close(on)


def _checks(conn, day: str, start: int, end: int) -> list[tuple[float, str]]:
    """(minute, kind) of each check of one session before `end`, in order. The loop starts before the day's
    hours and can place nothing until they do, so a check then is not one that was not armed."""
    out = []
    for ran_at, phase, status in conn.execute(
        "SELECT ran_at, phase, status FROM ladder_loop_iterations WHERE session_date = ? ORDER BY ran_at",
        (day,),
    ):
        t = datetime.fromtimestamp(float(ran_at), _et.ET)
        m = t.hour * 60 + t.minute + t.second / 60.0
        if t.date().isoformat() == day and m < end:
            kind = _check_kind(phase, status)
            out.append((m, "ok" if kind == "not_armed" and m < start else kind))
    return out


def _check_kind(phase: str, status: str) -> str:
    if phase == "sweep_failed" or status != "ok":
        return "broker_unread"
    return "not_armed" if phase in ("reconcile", "cancel_only") else "ok"


def _often(r: dict, minutes: float) -> bool:
    """Whether a note was written on nearly every check of the `minutes` from its first to its last."""
    return int(r["n"] or 0) >= 0.8 * minutes


def _stretches(points: list[tuple[float, str]], start: int, end: int) -> list[dict]:
    """The stretches of [start, end) that were not `ok`: a run of checks of one other kind, and `no_check`
    where two checks lie further apart than one follows another. Each check stands until the next one."""
    out: list[dict] = []

    def add(a: float, b: float, kind: str) -> None:
        a, b = round(max(a, start)), round(min(b, end))
        if b <= a:
            return
        if out and out[-1]["kind"] == kind and out[-1]["_b"] == a:
            out[-1].update(_b=b, to=_clock(b), minutes=out[-1]["minutes"] + b - a)
        else:
            out.append({"from": _clock(a), "to": _clock(b), "kind": kind, "minutes": b - a, "_a": a, "_b": b})

    inside = [(m, k) for m, k in points if start - 1 <= m < end]
    if not inside:
        add(start, end, "no_check")
        return out
    if inside[0][0] - start > CHECK_MINUTES:
        add(start, inside[0][0], "no_check")
    for i, (m, k) in enumerate(inside):
        after = inside[i + 1][0] if i + 1 < len(inside) else end
        late = after - m > CHECK_MINUTES
        if k != "ok":
            add(m, m + 1 if late else after, k)
        if late:
            add(m + 1, after, "no_check")
    return out


def _public(rows: list[dict]) -> list[dict]:
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]


def _watch(stretches: list[list[dict]], start: int, end: int) -> dict:
    """How many minutes nothing was missed in, over every list of stretches given."""
    missed = {m for rows in stretches for r in rows for m in range(r["_a"], r["_b"])}
    return {
        "from": _clock(start),
        "to": _clock(end),
        "minutes": end - start,
        "full": end - start - len(missed),
    }


# --------------------------------------------------------------------------- paper
def _paper_skips(conn, lots: list[dict]) -> list[dict]:
    """Every buy an arm skipped, once for each arm, fund and day, with the first limit that stopped it. A step
    refused and then bought later that day is not skipped; where the arm was refused again after that buy, the
    skip is of a later step, whose price the journal's one row does not keep."""
    out: dict[tuple, dict] = {}
    for d, arm, symbol, reason, first, last, detail in conn.execute(
        "SELECT trade_date, arm, symbol, reason, first_ts, last_ts, detail FROM ladder_decisions "
        "WHERE mode = 'entry' AND accepted = 0 ORDER BY first_ts, id"
    ):
        if reason in AT_STEP and _full_session(d):
            price = _loads(detail).get("level")
            bought = [
                x["buy_time"][:19]
                for x in lots
                if (x["arm"], x["symbol"], x["buy_session"]) == (arm, symbol, d)
                and x["buy_time"][:19] >= first[:19]
                and None not in (price, x["buy_level"])
                and abs(x["buy_level"] - price) < 0.005
            ]
            if bought and last[:19] < min(bought):
                continue
            out.setdefault(
                (arm, symbol, d),
                {
                    "arm": arm,
                    "date": d,
                    "symbol": symbol,
                    "at": _day._hm(last if bought else first),
                    "price": None if bought else price,
                    "why": reason,
                },
            )
    return list(out.values())


def _next_step(a: dict, f: str, p: dict | None, lots: list[dict], skips: list[dict], off: str | None) -> dict:
    """What the arm did at its step on one fund: skipped it, bought it, or never had the price reach it. `off`
    says why its steps that session are not worked out: `arm_off` for an arm that no longer runs, `not_begun`
    for a session before its record."""
    held = sum(1 for x in a["open_lots"] if x["symbol"] == f)
    out = {
        "state": "waiting",
        "price": None,
        "at": None,
        "why": None,
        "held": held,
        "cap": None if p is None else int(p["max_open_lots"]),
        "bought": len(lots),
    }
    if skips:
        s = skips[-1]
        return {**out, "state": "skipped", "price": s["price"], "at": s["at"], "why": s["why"]}
    if p is None:
        return {**out, "state": "bought" if lots else "not_traded", "why": off, **_at(lots)}
    if lots:
        return {**out, "state": "bought", **_at(lots)}
    steps = a["steps"].get(f) or []
    if not steps:
        return {**out, "state": "no_step"}
    return {**out, "price": steps[0]["price"], "why": steps[0]["waits"]}


def _at(lots: list[dict]) -> dict:
    return {"price": lots[-1]["buy_price"], "at": _day._hm(lots[-1]["buy_time"])} if lots else {}


def _paper_log(conn, day: str, arm: str, lots: list[dict]) -> list[dict]:
    """The arm's day in order: each lot bought and sold, and each reason it did not buy."""
    rows = []
    for x in lots:
        lot = {"symbol": x["symbol"], "shares": x["quantity"]}
        if x["buy_session"] == day:
            rows.append(_entry(x["buy_time"], "bought", **lot, price=x["buy_price"], value=x["entry_value"]))
        if x["status"] == "closed" and x["sell_session"] == day:
            rows.append(
                _entry(
                    x["sell_time"],
                    "sold",
                    **lot,
                    price=x["sell_price"],
                    value=x["net_pnl"],
                    code=x["exit_reason"],
                )
            )
    for symbol, reason, n, first, last, detail in conn.execute(
        "SELECT symbol, reason, occurrences, first_ts, last_ts, detail FROM ladder_decisions "
        "WHERE trade_date = ? AND arm = ? AND mode = 'entry' AND accepted = 0 ORDER BY first_ts, id",
        (day, arm),
    ):
        rows.append(
            _entry(
                first,
                "no_buy",
                to=last,
                symbol=symbol,
                code=reason,
                checks=n,
                price=_loads(detail).get("level"),
                routine=reason not in (*AT_STEP, paper_loop.HALF_DAY_REASON, "no_reference_close"),
            )
        )
    return _in_order(rows)


def _entry(ts: str | None, kind: str, **over) -> dict:
    last = over.pop("to", None)
    row = {
        "at": _day._hm(ts),
        "to": _day._hm(last),
        "kind": kind,
        "code": None,
        "symbol": None,
        "side": None,
        "shares": None,
        "price": None,
        "value": None,
        "checks": None,
        "orders": 1,
        "routine": False,
        "_ts": ts or "",
    }
    return {**row, **over}


#: What comes first within one second: the fill, then the order it led to.
_ORDER = {"bought": 0, "sold": 0}


def _in_order(rows: list[dict]) -> list[dict]:
    return _public(sorted(rows, key=lambda r: (r["_ts"][:16], _ORDER.get(r["kind"], 1), r["_ts"])))


def paper_decisions(config: dict, conn, day: str | None = None) -> dict:
    """One paper session: each arm at its step, its log, and whether the loop saw every minute; and each arm's
    skipped buys since it began."""
    read = _day.paper_day(config, conn, day)
    day = read["date"]
    params, names = paper_loop.arms(config), stream_request.names(config)
    funds = list(read["funds"])  # a fund the config has since dropped stays on the sessions it traded
    lots = [dict(r) for r in conn.execute("SELECT * FROM ladder_positions ORDER BY buy_time, id")]
    skips = _paper_skips(conn, lots)
    noted = {
        arm: (first, last)
        for arm, first, last in conn.execute(
            "SELECT arm, MIN(trade_date), MAX(trade_date) FROM ladder_decisions GROUP BY arm"
        )
    }
    held_days = [d for d in read["sessions"]["all"] if _full_session(d)]
    out = []
    for a in read["arms"]:
        arm = a["arm"]
        mine = [x for x in lots if x["arm"] == arm]
        first, last = noted.get(arm, (None, None))
        began = min((d for d in (arms._since(conn, arm), first) if d is not None), default=None)
        # An arm switched off has no session after the last one on its record.
        ended = None if a["enabled"] else max([last or "", *(x["buy_session"] for x in mine)])
        steps = {}
        for f in funds:
            off = (
                "arm_off" if arm not in params else "not_begun" if day < (began or _et.today_iso()) else None
            )
            p = None
            if off is None and f in names:
                p = _day._on_fund({arm: params[arm]}, names, f).get(arm)
            steps[f] = _next_step(
                a,
                f,
                p,
                [x for x in mine if x["symbol"] == f and x["buy_session"] == day],
                [s for s in skips if (s["arm"], s["symbol"], s["date"]) == (arm, f, day)],
                off,
            )
        ours = [s for s in skips if s["arm"] == arm]
        out.append(
            {
                "arm": arm,
                "enabled": a["enabled"],
                "since": began,
                "sessions": sum(1 for d in held_days if began is not None and began <= d <= (ended or d)),
                "steps": steps,
                "skips": {w: sum(1 for s in ours if s["why"] == w) for w in AT_STEP},
                "log": _paper_log(conn, day, arm, mine),
            }
        )
    start, end = _window(read["hours"], day)
    checks = _stretches(_checks(conn, day, start, end), start, end)
    quotes = {f: g for f in funds if (g := _quote_gaps(conn, f, day, start, end)) is not None}
    shown = {a["arm"] for a in out}
    return {
        "ok": True,
        "mode": "paper",
        "date": day,
        "sessions": read["sessions"],
        "today": read["today"],
        "hours": read["hours"],
        "half_day": _cal.is_early_close(date.fromisoformat(day)),
        "live_arm": read["live_arm"],
        "twin_arm": read["twin_arm"],
        "funds": [_low_of(f, read["funds"][f]) for f in funds],
        "arms": out,
        "skipped": sum(1 for s in skips if s["date"] == day and s["arm"] in shown),
        "watch": {
            **_watch([checks, *quotes.values()], start, end),
            "until": _clock(_last_minute(read["hours"], day)),
            "checked": _watch([checks], start, end)["full"],
            "gaps": _public(checks),
            "quotes": {f: _public(v) for f, v in quotes.items()},
        },
    }


def _low_of(symbol: str, f: dict) -> dict:
    return {"symbol": symbol, "low": f["low_ask"], "low_at": f["low_at"]}


def _quote_gaps(conn, symbol: str, day: str, start: int, end: int) -> list[dict] | None:
    """The stretches one fund had no fresh quote, or None where the loop did not read it that session: every
    check records each fund it trades. A minute with no check at all is the loop's gap, not the fund's."""
    points = [
        (_min(ts), "ok" if status == "ok" else "no_quote")
        for ts, status in conn.execute(
            "SELECT ts, status FROM ladder_snapshots WHERE trade_date = ? AND symbol = ? AND kind = 'tick' "
            "ORDER BY ts, id",
            (day, symbol),
        )
    ]
    return [r for r in _stretches(points, start, end) if r["kind"] == "no_quote"] if points else None


# --------------------------------------------------------------------------- live
def _journal(live) -> list[dict]:
    return [
        dict(zip(("date", "symbol", "mode", "reason", "n", "first", "last", "detail"), r, strict=True))
        for r in live.execute(
            "SELECT trade_date, symbol, mode, reason, occurrences, first_ts, last_ts, detail "
            "FROM ladder_decisions ORDER BY first_ts, id"
        )
    ]


def _order_rows(live) -> list[dict]:
    if not _day._has_table(live, "ladder_orders"):
        return []
    return [dict(r) for r in live.execute("SELECT * FROM ladder_orders ORDER BY id")]


def _sent(journal: list[dict]) -> dict[str, dict[str, list[dict]]]:
    """Each order's journal rows by its id: `place`, `cancel`, and `refused` for a cancel turned down."""
    out: dict[str, dict[str, list[dict]]] = {}
    for r in journal:
        words = r["reason"].split(" ")
        if r["mode"] not in ("order", "refused") or len(words) < 4 or words[0] not in ("place", "cancel"):
            continue
        kind = words[0] if r["mode"] == "order" else f"{words[0]}_refused"
        out.setdefault(words[3], {}).setdefault(kind, []).append(r)
    return out


def _cancel_reason(r: dict, placed: str | None, end: int) -> str | None:
    """Why the last of one order's cancels was sent. The journal keeps the first one's reason, so where the
    order was placed again since, the later cancel's is known only when it came after the buying hours."""
    if (placed or "") <= r["first"]:
        return _code(_loads(r["detail"]).get("reason")) or None
    return "after_disarm_at" if _min(r["last"]) >= end else None


def _end(o: dict, sent: dict, end: int) -> str:
    """How an order ended the last time it was placed, from its state and its cancel's journaled reason."""
    placed = o["placed_at"] or ""
    if not o["final"]:
        return "resting"
    if o["state"] == "filled":
        return "filled"
    if int(o["filled_shares"] or 0) > 0:
        return "part_filled"
    rows = [r for r in sent.get("cancel") or [] if r["last"] >= placed]
    refused = max((r["last"] for r in sent.get("cancel_refused") or []), default="")
    if refused >= max([placed, *(r["last"] for r in rows)]) and refused and o["state"] != "cancelled":
        return "cancel_refused"
    if rows:
        return CANCEL_ENDS.get(_cancel_reason(rows[-1], placed, end), "other")
    return "other" if (o["cancel_requested_at"] or "") > placed else "broker"


def _spans(o: dict, sent: dict, end: str) -> list[tuple[str, str]]:
    """The stretches the order rested, as stamps. An order placed again under the same id keeps one row, so
    its earlier stretch is the journal's: first placed to first cancelled."""
    if not o["placed_at"]:
        return []
    placed, cancels = sent.get("place") or [], sent.get("cancel") or []
    out = []
    if placed and cancels and placed[0]["first"] < o["placed_at"] and cancels[0]["first"] < o["placed_at"]:
        out.append((placed[0]["first"], cancels[0]["first"]))
    stop = o["filled_at"] if o["state"] == "filled" else None
    stop = stop or (o["cancel_requested_at"] if o["final"] else None)
    if stop is None or stop < o["placed_at"]:
        stop = o["updated_at"] if o["final"] and (o["updated_at"] or "") > o["placed_at"] else end
    return [*out, (o["placed_at"], stop)]


def _resting(rows: list[dict], symbol: str, step: int, day: str, ts: str) -> bool:
    return any(
        o["side"] == "buy"
        and o["symbol"] == symbol
        and o["_step"] == step
        and o["placed_session"] == day
        and any(a[:16] <= ts[:16] <= b[:16] for a, b in o["_spans"])
        for o in rows
    )


def _why(ts: str, symbol: str, step: int, day: str, rows, journal, checks) -> str:
    """Why live had no lot at a step the price reached at `ts`: a buy was resting there and did not fill; the
    loop's own check for that minute did not get to a plan; or the note covering that minute, the shortest
    first. A note written now and then covers only the minutes around its first and last. The lot cap comes
    last: live notes it for the step past its last one on every check, so it is the reason only where nothing
    else is, and here the step is the first with no lot and no order."""
    if _resting(rows, symbol, step, day, ts):
        return "resting"
    at = _min(ts)
    near = [c for c in checks if at - CHECK_MINUTES <= c[0] <= at + 1]
    if not near:
        return "no_check"
    kind = min(near, key=lambda c: abs(c[0] - at))[1]
    if kind != "ok":
        return kind
    spans = [
        (_code(r["reason"]) == "name_cap_full", _min(r["last"]) - _min(r["first"]), _code(r["reason"]))
        for r in journal
        if r["mode"] == "blocked" and r["date"] == day and r["symbol"] in (symbol, "-") and _covers(r, ts)
    ]
    return min(spans)[2] if spans else "not_recorded"


def _covers(r: dict, ts: str) -> bool:
    at, a, b = _min(ts), _min(r["first"]), _min(r["last"])
    if not (r["first"][:16] <= ts[:16] <= r["last"][:16]):
        return False
    return _often(r, b - a) or min(at - a, b - at) <= CHECK_MINUTES


def _fund_of(symbol: str | None) -> str | None:
    """The fund a journal row is about: its symbol, or the one in a lot's id."""
    if symbol in (None, "-"):
        return None
    parts = symbol.split(":")
    return parts[1] if len(parts) > 1 else symbol


def _ref(live, symbol: str, day: str, fund: dict) -> float | None:
    """The close live's steps are worked from: the one it latched, else the one paper recorded."""
    latched = _day._has_table(live, "ladder_reference_latches")
    return (live_db.reference_latch(live, symbol, day) if latched else None) or fund.get("ref_close")


def _day_funds(live, rows, journal, held) -> dict[str, set[str]]:
    """The funds live traded each session, from its own record: a close it latched, a buy it sent, a lot, or
    a note of why it bought none."""
    out: dict[str, set[str]] = {}
    seen = [(o["placed_session"], o["symbol"]) for o in rows if o["side"] == "buy"]
    seen += [(x["buy_session"], x["symbol"]) for x in held]
    seen += [(r["date"], r["symbol"]) for r in journal if r["mode"] == "blocked" and r["symbol"] != "-"]
    if _day._has_table(live, "ladder_reference_latches"):
        seen += list(live.execute("SELECT session, symbol FROM ladder_reference_latches"))
    for d, f in seen:
        out.setdefault(d, set()).add(f)
    return out


def _live_step(
    p, symbol: str, day: str, n: int, rows: list[dict], lots: dict[int, dict], ref
) -> float | None:
    """Live's n-th buy price of a session: the lot's own level, the order's, else worked from the close."""
    if n in lots and lots[n]["buy_level"] is not None:
        return float(lots[n]["buy_level"])
    for o in reversed(rows):
        if (o["side"], o["symbol"], o["placed_session"], o["_step"]) == ("buy", symbol, day, n):
            return float(o["limit_price"])
    return rules.buy_level(
        p["entry"], ref_close=ref, last_buy=None, drop=float(p["drop"]), bought_today=n - 1
    )


def _lot_step(lot: dict) -> int | None:
    try:
        return int(str(lot["position_id"]).rsplit(":", 1)[-1])
    except ValueError:
        return None


def _live_skips(
    live, paper, p, hours: dict, since: str, rows, journal, held: list[dict]
) -> tuple[list, list, list]:
    """(the buys live skipped, the sessions it could buy in, the full sessions it never could). A session
    counts when a check could place orders; the skipped step is the first with no lot that the price
    reached."""
    today, traded = _et.today_iso(), _day_funds(live, rows, journal, held)
    ran = {
        r[0]
        for r in live.execute(
            "SELECT DISTINCT session_date FROM ladder_loop_iterations "
            "WHERE phase = 'live' AND session_date >= ?",
            (since,),
        )
    }
    days, idle, d = [], [], date.fromisoformat(since)
    while d.isoformat() <= today:
        on = d.isoformat()
        if _full_session(on):
            if on in ran:
                days.append(on)
            elif on < today:
                idle.append(on)
        d = _cal.next_trading_day(d)
    if p is None or paper is None or p["entry"] not in FIXED_STEPS:
        return [], days, idle
    out = []
    for on in days:
        start, end = _window(hours, on)
        checks = None
        for f in sorted(traded.get(on) or p["funds"]):
            lots = {
                _lot_step(x): x for x in held if x["symbol"] == f and x["buy_session"] == on and _lot_step(x)
            }
            ticks = [
                (ts, ask)
                for ts, ask in paper.execute(
                    "SELECT ts, ask FROM ladder_snapshots WHERE trade_date = ? AND symbol = ? "
                    "AND kind = 'tick' AND status = 'ok' AND bid IS NOT NULL AND ask IS NOT NULL "
                    "ORDER BY ts, id",
                    (on, f),
                )
                if start <= _min(ts) < end
            ]
            if not ticks:
                continue
            low = min(ask for _, ask in ticks)
            hours_of = {"session_start": hours["start"], "session_end": hours["end"]}
            ref = _ref(live, f, on, _day._fund_day(paper, f, on, hours_of))
            for n in range(1, 2 if p["entry"] == "once" else 25):
                price = _live_step(p, f, on, n, rows, lots, ref)
                if price is None or low > price:
                    break
                if n in lots:
                    continue
                ts = next(t for t, ask in ticks if ask <= price)
                if on == today and _min(ts) > end - FILL_MINUTES:
                    break  # a fill this new may not be in the ledger yet
                checks = _checks(live, on, start, end) if checks is None else checks
                out.append(
                    {
                        "date": on,
                        "symbol": f,
                        "at": _day._hm(ts),
                        "step": n,
                        "price": round(price, 2),
                        "low": low,
                        "why": _why(ts, f, n, on, rows, journal, checks),
                    }
                )
                break
    return out, days, idle


def _live_log(journal: list[dict], rows: list[dict], held: list[dict], day: str, end: int) -> list[dict]:
    """Live's day in order: each fill, each order sent or cancelled (those sent in the same minute for the
    same reason as one entry), and each note, with the ones it writes every day marked `routine`. An order
    placed or cancelled more than once has an entry for the first time and the last."""
    out = []
    for x in held:
        lot = {"symbol": x["symbol"], "shares": x["quantity"]}
        if x["buy_session"] == day:
            out.append(_entry(x["buy_time"], "bought", **lot, price=x["buy_price"], value=x["entry_value"]))
        if x["status"] == "closed" and x["sell_session"] == day:
            out.append(
                _entry(
                    x["sell_time"],
                    "sold",
                    **lot,
                    price=x["sell_price"],
                    value=x["net_pnl"],
                    code=x["exit_reason"],
                )
            )
    by_id = {o["client_id"]: o for o in rows}
    folded: dict[tuple, dict] = {}
    for r in journal:
        if r["date"] != day:
            continue
        code, words, d = _code(r["reason"]), r["reason"].split(" "), _loads(r["detail"])
        sent = r["mode"] in ("order", "refused", "dry_run") and len(words) >= 4
        if sent:
            w = words[1:] if words[0] == "would" else words
            verb, side, symbol, cid = (*w, "", "", "")[:4]
            o = by_id.get(cid) or {}
            parsed = _terms(cid)
            why = _code(d.get("reason"))
            kind = {"order": verb, "refused": "refused", "dry_run": f"would_{verb}"}[r["mode"]]
            shares, price = (
                parsed.get("shares") or o.get("shares"),
                parsed.get("price") or o.get("limit_price"),
            )
            times = [(r["first"], r["last"], why)]
            if r["mode"] == "order" and r["last"][:16] > r["first"][:16]:
                again = _cancel_reason(r, o.get("placed_at"), end) if verb == "cancel" else why
                times = [(r["first"], None, why), (r["last"], None, again)]
            for first, last, code in times:
                key = (first[:16], kind, verb, side, symbol, code)
                if key in folded:
                    folded[key]["orders"] += 1
                    folded[key]["prices"].append(price)
                    continue
                row = _entry(
                    first,
                    kind,
                    to=last,
                    symbol=symbol,
                    side=side,
                    code=f"{verb}_{side}" if kind == "refused" else code,
                    shares=shares,
                    price=price,
                    checks=r["n"],
                    routine=kind == "cancel" and code == "after_disarm_at",
                )
                folded[key] = {**row, "prices": [price]}
                out.append(folded[key])
        else:
            kind = {"blocked": "no_buy"}.get(r["mode"], r["mode"])
            symbol = _fund_of(r["symbol"])
            out.append(
                _entry(
                    r["first"],
                    kind,
                    to=r["last"],
                    symbol=symbol,
                    code=code,
                    checks=r["n"],
                    routine=kind == "no_buy" and code in ROUTINE,
                )
            )
    return _in_order(out)


def _lanes(rows: list[dict], held: list[dict], day: str, start: int, end: int) -> list[dict]:
    """When live had a buy resting on each fund, and a sell on each lot, through the day's hours."""

    def inside(spans: list[tuple[str, str]]) -> list[tuple[int, int]]:
        cut = []
        for a, b in spans:
            if a[:10] > day or b[:10] < day:
                continue
            x = start if a[:10] < day else max(start, round(_min(a)))
            y = end if b[:10] > day else min(end, round(_min(b)))
            if y > x:
                cut.append((x, y))
        merged: list[tuple[int, int]] = []
        for x, y in sorted(cut):
            if merged and x <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], y))
            else:
                merged.append((x, y))
        return merged

    def lane(side: str, symbol: str, mine: list[dict], price: float | None, lot: str | None) -> dict | None:
        spans = inside([s for o in mine for s in o["_spans"]])
        fills = sorted(
            _day._hm(o["filled_at"])
            for o in mine
            if o["state"] == "filled"
            and (o["filled_at"] or "")[:10] == day
            and start <= _min(o["filled_at"]) < end
        )
        if not spans and not fills:
            return None
        return {
            "side": side,
            "symbol": symbol,
            "lot": lot,
            "price": price,
            "spans": [[_clock(a), _clock(b)] for a, b in spans],
            "fills": fills,
        }

    out = []
    for f in sorted({o["symbol"] for o in rows if o["side"] == "buy"}):
        out.append(lane("buy", f, [o for o in rows if o["side"] == "buy" and o["symbol"] == f], None, None))
    by_lot = {x["position_id"]: x for x in held}
    for pid in by_lot:
        mine = [o for o in rows if o["side"] == "sell" and o["lot_id"] == pid]
        if mine:
            out.append(lane("sell", mine[-1]["symbol"], mine, mine[-1]["limit_price"], pid))
    return [x for x in out if x is not None]


def _alerts(journal: list[dict], since: str | None) -> list[dict]:
    return [
        {
            "date": r["date"],
            "at": _day._hm(r["first"]),
            "to": _day._hm(r["last"]),
            "code": _code(r["reason"]),
            "symbol": _fund_of(r["symbol"]),
            "checks": int(r["n"] or 0),
        }
        for r in journal
        if r["mode"] == "alert" and since is not None and r["date"] >= since
    ]


def live_decisions(config: dict, live, paper, day: str | None = None) -> dict:
    """One live session: its steps, its log and whether the loop checked every minute; and, since live's
    first order, the buys it skipped, how each order ended and its alerts."""
    if paper is None:
        return {"ok": False, "error": "no paper ledger: live's prices are the ones the paper loop records"}
    read = _day.live_day(config, live, paper, day)
    day = read["date"]
    since = _day.live_start(live)
    p = _day._live_params(config)
    journal, held = (
        _journal(live),
        [dict(r) for r in live.execute("SELECT * FROM ladder_positions ORDER BY buy_time, id")],
    )
    sent, now = _sent(journal), _et.now_iso()
    hours_end = hhmm_to_min(read["hours"]["end"], 20 * 60)
    rows = []
    for o in _order_rows(live):
        mine = sent.get(o["client_id"], {})
        parsed = _terms(o["client_id"])
        rows.append({**o, "_step": parsed.get("n"), "_spans": _spans(o, mine, now)})
        rows[-1]["_end"] = _end(o, mine, hours_end)
    rows.sort(key=lambda o: o["placed_at"] or "")  # the last one placed at a step has its price
    skips, days, idle = (
        _live_skips(live, paper, p, read["hours"], since, rows, journal, held) if since else ([], [], [])
    )
    start, end = _window(read["hours"], day)
    checks = _stretches(_checks(live, day, start, end), start, end)
    blind, scattered = _blind(journal, checks, day, start, end)
    # The funds live traded that session, the config's first; today's config too, while the day has no record.
    traded = _day_funds(live, rows, journal, held).get(day, set())
    if not traded or day == _et.today_iso():
        traded = traded | set(read["funds"])
    funds = [f for f in read["funds"] if f in traded] + sorted(traded - set(read["funds"]))
    base = {"session_start": read["hours"]["start"], "session_end": read["hours"]["end"]}
    fund_days = {f: read["fund_days"].get(f) or _day._fund_day(paper, f, day, base) for f in funds}
    refs = {f: _ref(live, f, day, fund_days[f]) for f in funds}
    steps = {
        f: _live_steps_of(
            f,
            day,
            held,
            rows,
            read["steps"].get(f) or [],
            [s for s in skips if (s["date"], s["symbol"]) == (day, f)],
        )
        for f in funds
    }
    return {
        "ok": True,
        "mode": "live",
        "date": day,
        "sessions": read["sessions"],
        "today": read["today"],
        "hours": read["hours"],
        "half_day": _cal.is_early_close(date.fromisoformat(day)),
        "arm": read["arm"],
        "dry_run": read["dry_run"],
        "since": since,
        "funds": [
            {
                **_low_of(f, fund_days[f]),
                "ref_close": refs[f],
                "bid": fund_days[f].get("last_bid"),
                "steps": steps[f],
            }
            for f in funds
        ],
        "skips_known": p is not None and p["entry"] in FIXED_STEPS,
        "skips": skips[::-1],
        "skip_sessions": len(days),
        "counted": day in days,  # whether the shown session is one of them
        "idle_sessions": idle,
        "log": _live_log(journal, rows, held, day, hours_end),
        "orders": [
            {
                "side": o["side"],
                "symbol": o["symbol"],
                "shares": o["shares"],
                "price": o["limit_price"],
                "step": o["_step"],
                "placed_date": o["placed_session"],
                "placed_at": _day._hm(o["placed_at"]),
                "end": o["_end"],
                "ended_date": (o["filled_at"] or "")[:10] or o["ended_session"],
                "fill_price": o["fill_price"],
            }
            for o in reversed(rows)
        ],
        "alerts": _alerts(journal, since)[::-1],
        "watch": {
            **_watch([checks, blind], start, end),
            "until": _clock(_last_minute(read["hours"], day)),
            "gaps": _public(sorted([*checks, *blind], key=lambda r: r["_a"])),
            "scattered": scattered,
            "lanes": _lanes(rows, held, day, start, end),
        },
    }


#: Live's notes that it could not read what a new buy needs, and the gap each one is.
BLIND = {
    "positions_unreadable": "positions_unreadable",
    "cash_unreadable": "cash_unreadable",
    "no_fresh_quote": "no_quote",
}


def _blind(
    journal: list[dict], checks: list[dict], day: str, start: int, end: int
) -> tuple[list[dict], list[dict]]:
    """(the stretches live checked but could not read its positions, its cash or a fund's price, so it planned
    no buy; the notes of one that came and went). A note written on nearly every check is a stretch. Of one
    that came and went the journal keeps only the first minute, the last and how many checks, so those two
    minutes are its stretches and the rest are known to be somewhere between. Live notes its positions or its
    cash once for each fund, which is one trouble; a quote is a fund's own. One that lies inside the minutes
    already missed (`checks`, and the stretches here) adds nothing."""
    out, scattered = [], {}
    for r in journal:
        kind = BLIND.get(_code(r["reason"]))
        if r["date"] != day or r["mode"] != "blocked" or kind is None:
            continue
        a, b = max(start, int(_min(r["first"]))), min(end, int(_min(r["last"])) + 1)
        if b <= a:
            continue
        spans = [(a, b)]
        if not _often(r, b - a):
            # Today, the last minute is still running, and is not one of the day's yet.
            spans = [(a, a + 1), *([(b - 1, b)] if _min(r["last"]) < end else [])]
            if int(r["n"] or 0) > 2:
                seen = scattered.setdefault((kind, r["symbol"]), [a, b, 0])
                seen[:] = [min(seen[0], a), max(seen[1], b), seen[2] + int(r["n"])]
        for x, y in spans:
            out.append({"from": _clock(x), "to": _clock(y), "kind": kind, "minutes": y - x, "_a": x, "_b": y})
    missed = {m for r in [*checks, *out] for m in range(r["_a"], r["_b"])}
    said: dict[tuple, dict] = {}
    for (kind, symbol), (a, b, n) in scattered.items():
        of = _fund_of(symbol) if kind == "no_quote" else None
        if said.get((kind, of), {"checks": 0})["checks"] < n and not missed.issuperset(range(a, b)):
            said[kind, of] = {"from": _clock(a), "to": _clock(b), "kind": kind, "symbol": of, "checks": n}
    return out, list(said.values())


def _live_steps_of(f: str, day: str, held, rows, ahead: list, skips: list[dict]) -> list[dict]:
    """The day's steps on one fund: each bought, then a skipped one, then those the price did not reach, each
    at its last order's price and with what keeps a buy from resting there at the close, or now (`ahead`)."""
    out: dict[int, dict] = {}
    for x in held:
        n = _lot_step(x)
        if x["symbol"] == f and x["buy_session"] == day and n:
            out[n] = {
                "step": n,
                "price": x["buy_level"] if x["buy_level"] is not None else x["buy_price"],
                "state": "bought",
                "at": _day._hm(x["buy_time"]),
                "why": None,
                "shares": x["quantity"],
                "value": x["entry_value"],
            }
    blank = {"at": None, "why": None, "shares": None, "value": None}
    for s in skips:
        out[s["step"]] = {**blank, "step": s["step"], "price": s["price"], "state": "skipped", "at": s["at"]}
        out[s["step"]]["why"] = s["why"]
    for o in reversed(rows):
        if (o["side"], o["symbol"], o["placed_session"]) == ("buy", f, day) and o["_step"]:
            out.setdefault(
                o["_step"], {**blank, "step": o["_step"], "price": o["limit_price"], "state": "waiting"}
            )
    n, bought = max(out, default=0), sum(1 for x in out.values() if x["state"] == "bought")
    for i, s in enumerate(ahead):
        # The order can stand at an earlier plan's price, so the step's number finds it too.
        same = next(
            (x for x in out.values() if abs(x["price"] - s["price"]) < 0.005), out.get(bought + 1 + i)
        )
        if same is not None:
            if same["state"] == "waiting":
                same["why"] = s["waits"]
        elif i < 2 and len(out) < 3:
            n += 1
            out[n] = {**blank, "step": n, "price": s["price"], "state": "waiting", "why": s["waits"]}
    return [out[k] for k in sorted(out)]


__all__ = ["live_decisions", "paper_decisions"]
