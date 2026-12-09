"""The forward read, per arm: closed lots and their money, open lots and their hold, from the ledger.

Pure over rows. No verdict lives here: item 26 failed and item 27's `decay` passed, and paper says
what the rule did since its first lot, nothing more.

Two counts put paper in the group's own terms: lots sold within 18 days of purchase, and open lots
older than 18 days (their "trade hospital", where they write calls until the lot recovers). A
closed-lot win rate is always 100% under a no-stop rule; what matters is how much is in hospital.

`equity` is the same book by session: realized net so far, and realized plus the lots still open
marked at that session's last bid. Under a no-stop rule the realized line can only climb while held
lots fall, so the marked line is the one that says what the arm is worth.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from cherrypick.core import calendar as _cal

from cherrypick.ladder import rules

HOSPITAL_DAYS = 18  # the group's rule: a lot not sold within 18 days goes to their "trade hospital"


def summary(
    conn,
    arm: str | None = None,
    *,
    today: date | None = None,
    quotes: dict[str, dict] | None = None,
    in_session: bool = True,
) -> dict:
    """Each arm's forward read. Its held lots are marked one by one (`open_lots`, `overlay_mark`): at
    the lot's own recorded bid, or off-session at the fund's overnight bid in `quotes`. The arm's
    `open_marked` and `unrealised_at_bid` are the sums of those rows. A lot with no mark counts at
    minus its cost, as it always has here; `live_summary` counts it as unmarked instead."""
    today = today or date.today()
    sql, args = "SELECT * FROM ladder_positions", []
    if arm is not None:
        sql += " WHERE arm = ?"
        args.append(arm)
    rows = [dict(r) for r in conn.execute(sql + " ORDER BY buy_time", args)]
    out: dict[str, dict] = {}
    for r in rows:
        a = out.setdefault(
            r["arm"],
            {
                "lots": 0,
                "closed": 0,
                "open": 0,
                "net_pnl": 0.0,
                "gross_pnl": 0.0,
                "fees": 0.0,
                "hold_days": [],
                "open_cost": 0.0,
                "open_marked": 0.0,
                "oldest_open_days": None,
                "sold_within_18d": 0,
                "in_hospital": 0,
                "symbols": set(),
            },
        )
        a["lots"] += 1
        a["symbols"].add(r["symbol"])
        if r["status"] == "closed":
            a["closed"] += 1
            if (r["hold_days"] or 0) <= HOSPITAL_DAYS:
                a["sold_within_18d"] += 1
            a["net_pnl"] += r["net_pnl"] or 0.0
            a["gross_pnl"] += r["gross_pnl"] or 0.0
            a["fees"] += r["fees"] or 0.0
            a["hold_days"].append(r["hold_days"] or 0)
        else:
            a["open"] += 1
            a["open_cost"] += -(r["entry_value"] or 0.0)
            age = (today - date.fromisoformat(r["buy_session"])).days
            a["oldest_open_days"] = max(a["oldest_open_days"] or 0, age)
            if age > HOSPITAL_DAYS:
                a["in_hospital"] += 1
    held = [r for r in rows if r["status"] != "closed"]
    marks: dict[str, dict | None] = {}
    lots = []
    for r in held:
        recorded = None if r["last_bid"] is None else {"bid": float(r["last_bid"]), "at": r["last_mark_time"]}
        m = overlay_mark(recorded, (quotes or {}).get(r["symbol"]), in_session=in_session)
        lots.append(_marked_lot(r, m))
        if m is not None and (marks.get(r["symbol"]) is None or _later(m["at"], marks[r["symbol"]]["at"])):
            marks[r["symbol"]] = m
    _arm_marks(out, held, lots, unmarked_is_unknown=False)
    for a in out.values():
        holds = sorted(a.pop("hold_days"))
        a["median_hold_days"] = holds[len(holds) // 2] if holds else None
        a["longest_closed_hold_days"] = holds[-1] if holds else None
        a["symbols"] = sorted(a["symbols"])
        for k in ("net_pnl", "gross_pnl", "fees", "open_cost"):
            a[k] = round(a[k], 2)
    return {"arms": out, "marks": {k: v for k, v in marks.items() if v is not None}, "open_lots": lots}


# An off-session quote older than this is no mark: the streamer's own line for a silent overnight quote
# (`overnight_stale_seconds`). The paper loop's 120 s would flip a quiet fund between two marks.
OVERNIGHT_MAX_QUOTE_AGE_SECONDS = 900


def _later(a: str | None, b: str | None) -> bool:
    if a is None:
        return False
    if b is None:
        return True
    return datetime.fromisoformat(a) > datetime.fromisoformat(b)


def overlay_mark(recorded: dict | None, quote: dict | None, *, in_session: bool) -> dict | None:
    """One fund's mark for display: {bid, at, source}, or None when there is none.

    `recorded` is the bid the paper loop last wrote ({bid, at}); `quote` is the fund's usable quote
    from the stream cache ({bid, at}, already age-gated at `OVERNIGHT_MAX_QUOTE_AGE_SECONDS`). Off
    session, a quote with a bid above zero that is newer than the record is the mark (`overnight`);
    otherwise the record stands with its own time (`session`). In session the record always stands:
    the loop writes one a minute. Display only: nothing trades or gates on this."""
    if (
        not in_session
        and quote is not None
        and (quote.get("bid") or 0) > 0
        and (recorded is None or _later(quote.get("at"), recorded.get("at")))
    ):
        return {"bid": float(quote["bid"]), "at": quote["at"], "source": "overnight"}
    if recorded is None or recorded.get("bid") is None:
        return None
    return {"bid": recorded["bid"], "at": recorded["at"], "source": "session"}


def _marked_lot(r: dict, m: dict | None) -> dict:
    cost = -(r["entry_value"] or 0.0)
    value = None if m is None else round(r["quantity"] * m["bid"], 2)
    return {
        "position_id": r["position_id"],
        "symbol": r["symbol"],
        "bid": None if m is None else m["bid"],
        "at": None if m is None else m["at"],
        "source": None if m is None else m["source"],
        "value_at_bid": value,
        "change_at_bid": None if value is None else round(value - cost, 2),
    }


def _arm_marks(out: dict, held: list[dict], lots: list[dict], *, unmarked_is_unknown: bool) -> None:
    """Each arm's `open_marked` and `unrealised_at_bid` as the sums of its rows, so they add up to the
    cent. An unmarked lot makes the live arm's figures None; paper counts it at minus its cost."""
    per_arm: dict[str, dict] = {}
    for r, lot in zip(held, lots, strict=True):
        a = per_arm.setdefault(r["arm"], {"marked": 0.0, "change": 0.0, "unmarked": 0})
        if lot["value_at_bid"] is None:
            a["unmarked"] += 1
            a["change"] += r["entry_value"] or 0.0
        else:
            a["marked"] += lot["value_at_bid"]
            a["change"] += lot["change_at_bid"]
    for name, a in out.items():
        p = per_arm.get(name, {"marked": 0.0, "change": 0.0, "unmarked": 0})
        if unmarked_is_unknown:
            a["unmarked"] = p["unmarked"]
        if unmarked_is_unknown and p["unmarked"]:
            a["open_marked"] = None
            a["unrealised_at_bid"] = None
        else:
            a["open_marked"] = round(p["marked"], 2)
            a["unrealised_at_bid"] = round(p["change"], 2) if a["open"] else 0.0


def latest_marks(conn) -> dict[str, dict]:
    """fund -> {bid, at}: the latest tick that read a bid, from the paper loop's own record. The live
    loop stores no bid, so this is where a live lot's mark comes from (#1950)."""
    if conn is None:
        return {}
    has = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ladder_snapshots'")
    if has.fetchone() is None:
        return {}
    rows = conn.execute(
        "SELECT s.symbol, s.bid, s.ts FROM ladder_snapshots s JOIN ("
        "  SELECT symbol, MAX(id) AS id FROM ladder_snapshots"
        "  WHERE status = 'ok' AND bid IS NOT NULL GROUP BY symbol"
        ") last ON last.id = s.id"
    )
    return {r[0]: {"bid": float(r[1]), "at": r[2]} for r in rows}


def live_summary(
    live_conn,
    paper_conn,
    arm: str | None = None,
    *,
    today: date | None = None,
    quotes: dict[str, dict] | None = None,
    in_session: bool = True,
) -> dict:
    """`summary` over the live ledger, its held lots marked at paper's latest recorded bid for their
    fund (`latest_marks`), or off-session at the fund's overnight bid in `quotes` (`overlay_mark`),
    gross: shares times the bid, before the cost of selling. A held lot whose fund has no mark is
    unmarked: its arm's `open_marked` and `unrealised_at_bid` are None and `unmarked` counts it. Never
    zero and never minus the cost. `open_lots` is each held lot's mark; the arm's figures are their sums."""
    out = summary(live_conn, arm, today=today)
    recorded = latest_marks(paper_conn)
    sql, args = "SELECT * FROM ladder_positions WHERE status = 'open'", []
    if arm is not None:
        sql += " AND arm = ?"
        args.append(arm)
    held = [dict(r) for r in live_conn.execute(sql + " ORDER BY buy_time", args)]
    funds = set(recorded) | {r["symbol"] for r in held}
    marks = {f: overlay_mark(recorded.get(f), (quotes or {}).get(f), in_session=in_session) for f in funds}
    lots = [_marked_lot(r, marks.get(r["symbol"])) for r in held]
    _arm_marks(out["arms"], held, lots, unmarked_is_unknown=True)
    return {**out, "marks": {k: v for k, v in sorted(marks.items()) if v is not None}, "open_lots": lots}


def _session_bids(conn) -> dict[tuple[str, str], float]:
    """(session, fund) -> the bid of that session's last tick that read one. The feed ledger is the
    loop's own record of the quote it acted on, so the mark is the price paper would have sold at."""
    has = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ladder_snapshots'")
    if has.fetchone() is None:
        return {}
    rows = conn.execute(
        "SELECT s.trade_date, s.symbol, s.bid FROM ladder_snapshots s JOIN ("
        "  SELECT trade_date, symbol, MAX(id) AS id FROM ladder_snapshots"
        "  WHERE status = 'ok' AND bid IS NOT NULL GROUP BY trade_date, symbol"
        ") last ON last.id = s.id"
    )
    return {(r[0], r[1]): float(r[2]) for r in rows}


def _sessions(first: str, last: str) -> list[str]:
    d, end, out = date.fromisoformat(first), date.fromisoformat(last), []
    while d <= end:
        if _cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def equity(conn, arm: str | None = None, *, bids_from=None) -> dict:
    """Each arm's book by session, from its first buy to the last session the ledger saw.

    Per session: `realized` is the cumulative net of lots sold by its close; `unrealized` is what
    the lots still open at its close would net if sold at that session's last bid, by the same
    `rules.money` a sale books (both fills' fees included); `marked` is the two together. A lot
    bought and sold in one session is realized only. A session where an open lot's fund has no bid
    (the loop did not run, or read no quote) has `unrealized` and `marked` None and counts the lot
    in `unmarked`: a gap, never a carried-forward price. The latest session is marked at its latest
    tick, so while it is in progress the point moves.

    `bids_from` reads the session bids from another ledger: the live ledger stores none, so its book is
    marked at the paper loop's recorded bids (`cli equity --live`, #1950).
    """
    sql, args = "SELECT * FROM ladder_positions", []
    if arm is not None:
        sql += " WHERE arm = ?"
        args.append(arm)
    lots = [dict(r) for r in conn.execute(sql + " ORDER BY buy_session, id", args)]
    bids = _session_bids(conn if bids_from is None else bids_from)
    if not lots:
        return {"arms": {}}
    sold = [r["sell_session"] for r in lots if r["sell_session"]]
    last = max([s for s, _ in bids] + [r["buy_session"] for r in lots] + sold)
    by_arm: dict[str, list[dict]] = {}
    for r in lots:
        by_arm.setdefault(r["arm"], []).append(r)
    out: dict[str, list[dict]] = {}
    for name, rows in by_arm.items():
        points = []
        for s in _sessions(min(r["buy_session"] for r in rows), last):
            realized, unrealized, cost, held, unmarked = 0.0, 0.0, 0.0, 0, 0
            for r in rows:
                sold = r["status"] == "closed" and r["sell_session"] is not None
                if sold and r["sell_session"] <= s:
                    realized += r["net_pnl"] or 0.0
                elif r["buy_session"] <= s:
                    held += 1
                    cost += -(r["entry_value"] or 0.0)
                    bid = bids.get((s, r["symbol"]))
                    if bid is None:
                        unmarked += 1
                    else:
                        unrealized += rules.money(r["quantity"], r["buy_price"], bid)["net_pnl"]
            u = None if unmarked else round(unrealized, 2)
            points.append(
                {
                    "session": s,
                    "realized": round(realized, 2),
                    "unrealized": u,
                    "marked": None if u is None else round(realized + u, 2),
                    "open_lots": held,
                    "open_cost": round(cost, 2),
                    "unmarked": unmarked,
                }
            )
        out[name] = points
    return {"arms": out}
