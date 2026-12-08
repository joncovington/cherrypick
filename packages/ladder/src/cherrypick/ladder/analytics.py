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

from datetime import date, timedelta

from cherrypick.core import calendar as _cal

from cherrypick.ladder import rules

HOSPITAL_DAYS = 18  # the group's rule: a lot not sold within 18 days goes to their "trade hospital"


def summary(conn, arm: str | None = None, *, today: date | None = None) -> dict:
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
            if r["last_bid"] is not None:
                a["open_marked"] += r["quantity"] * r["last_bid"]
            age = (today - date.fromisoformat(r["buy_session"])).days
            a["oldest_open_days"] = max(a["oldest_open_days"] or 0, age)
            if age > HOSPITAL_DAYS:
                a["in_hospital"] += 1
    for a in out.values():
        holds = sorted(a.pop("hold_days"))
        a["median_hold_days"] = holds[len(holds) // 2] if holds else None
        a["longest_closed_hold_days"] = holds[-1] if holds else None
        a["unrealised_at_bid"] = round(a["open_marked"] - a["open_cost"], 2) if a["open"] else 0.0
        a["symbols"] = sorted(a["symbols"])
        for k in ("net_pnl", "gross_pnl", "fees", "open_cost", "open_marked"):
            a[k] = round(a[k], 2)
    return {"arms": out}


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


def live_summary(live_conn, paper_conn, arm: str | None = None, *, today: date | None = None) -> dict:
    """`summary` over the live ledger, its held lots marked at paper's latest recorded bid for their
    fund (`latest_marks`), gross: shares times the bid, before the cost of selling. A held lot whose
    fund has no recorded bid is unmarked: its arm's `open_marked` and `unrealised_at_bid` are None
    and `unmarked` counts it. Never zero and never minus the cost. `open_lots` is each held lot's mark."""
    out = summary(live_conn, arm, today=today)
    marks = latest_marks(paper_conn)
    sql, args = "SELECT * FROM ladder_positions WHERE status = 'open'", []
    if arm is not None:
        sql += " AND arm = ?"
        args.append(arm)
    held = [dict(r) for r in live_conn.execute(sql + " ORDER BY buy_time", args)]
    lots, per_arm = [], {}
    for r in held:
        m = marks.get(r["symbol"])
        cost = -(r["entry_value"] or 0.0)
        value = None if m is None else round(r["quantity"] * m["bid"], 2)
        lots.append(
            {
                "position_id": r["position_id"],
                "symbol": r["symbol"],
                "bid": None if m is None else m["bid"],
                "at": None if m is None else m["at"],
                "value_at_bid": value,
                "change_at_bid": None if value is None else round(value - cost, 2),
            }
        )
        a = per_arm.setdefault(r["arm"], {"marked": 0.0, "unmarked": 0})
        if value is None:
            a["unmarked"] += 1
        else:
            a["marked"] += value
    for name, a in out["arms"].items():
        p = per_arm.get(name, {"marked": 0.0, "unmarked": 0})
        a["unmarked"] = p["unmarked"]
        if p["unmarked"]:
            a["open_marked"] = None
            a["unrealised_at_bid"] = None
        else:
            a["open_marked"] = round(p["marked"], 2)
            a["unrealised_at_bid"] = round(p["marked"] - a["open_cost"], 2) if a["open"] else 0.0
    return {**out, "marks": marks, "open_lots": lots}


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
