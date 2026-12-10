"""One session, told as what happened: the facts the console's today tab words, read only.

`paper_day` reads the paper ledger for one session (the latest with data when none is named):

- **sessions**: every session the ledger holds, and this one's previous and next, for the stepper.
- **funds**: per fund, the previous close the loop read, the session's lowest ask and highest bid
  with their times, the last bid, a five-minute path of the mid, and the stretches with no usable
  quote (`gaps`: the loop recorded no fresh quote, or recorded nothing for more than `GAP_MINUTES`).
- **fills**: every buy and sale, the lots that share a minute, fund, side and price folded into one
  fill, each lot with its arm, shares, level or target and (for a sale) its money. A buy below its
  level, or a sale above its target, met a market already through it (`how = "gap"`); otherwise the
  price crossed the resting limit (`"crossed"`).
- **skipped**: the levels an arm reached and did not buy, from the loop's refusals (a cap, a half
  day, a lot too small), folded across the arms that skipped together, with the held count and cap.
- **arms**: per arm, live's paper twin first (`twin_arm`: the follower, from the session its `arms`
  break dates; none before it), then the live arm: the lots bought and sold, the realized money of
  the lots sold (gross, fees, net), the lots open at the close and their marked change over the
  session, gross at the session's last bid. Arms trade the same fills, so nothing here adds arms together.
- **next_buys**: where each arm would buy next at the session's close, by the module's own
  `rules.buy_level` and `paper_loop.chain_anchor`, folded by level; an arm at a cap has none.
- **next_session**: the next session's levels the same way, from the book at this close, once its
  reference close (this session's posted close) is known: recorded by the next session's ticks, or
  posted in the stream cache. Null until then.

Marks are gross at the session's last bid, before the cost of selling: shares times the bid less
the buy price, the basis the arm strip (`core.excursions.armmarked`) and the open lots use. A lot
bought this session is marked from its cost; a lot held over from the previous session's last bid.

`live_day` is the live ledger's session: the arm and disarm from the suite's arm journal, the
dry-run intents and blocks from the journal, the orders and lots of the session, the last tick's
checks when they are this session's, and paper's twin arm on the same funds for comparison.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime

from cherrypick.core import calendar as _cal
from cherrypick.core import clock as _et
from cherrypick.core import live as _live
from cherrypick.core.clock import hhmm_to_min

from cherrypick.ladder import analytics, db, live_gates, paper_loop, provider, rules, stream_request

GAP_MINUTES = 5  # a stretch with no recorded tick longer than this, inside the hours, is a gap
PATH_MINUTES = 5  # the price path's bucket
INTENT = re.compile(r"^would (place|cancel) (buy|sell) (\S+) (\S+)")


# --------------------------------------------------------------------------- helpers
def _hm(ts: str | None) -> str | None:
    return ts[11:16] if isinstance(ts, str) and len(ts) >= 16 else None


def _minute(ts: str) -> int:
    return int(ts[11:13]) * 60 + int(ts[14:16])


def _clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _has_table(conn, name: str) -> bool:
    return (
        conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone()
        is not None
    )


def sessions(conn) -> list[str]:
    """Every session the paper ledger holds anything for: a tick, a buy or a sale."""
    days: set[str] = set()
    if _has_table(conn, "ladder_snapshots"):
        days |= {r[0] for r in conn.execute("SELECT DISTINCT trade_date FROM ladder_snapshots")}
    for col in ("buy_session", "sell_session"):
        days |= {r[0] for r in conn.execute(f"SELECT DISTINCT {col} FROM ladder_positions") if r[0]}
    return sorted(days)


def _stepper(all_days: list[str], day: str) -> dict:
    before = [d for d in all_days if d < day]
    after = [d for d in all_days if d > day]
    return {
        "all": all_days,
        "prev": before[-1] if before else None,
        "next": after[0] if after else None,
        "latest": all_days[-1] if all_days else None,
    }


def _pick_day(all_days: list[str], day: str | None) -> str:
    if day:
        return date.fromisoformat(day).isoformat()
    return all_days[-1] if all_days else _et.today_iso()


def _round(x: float) -> float:
    return round(x + 0.0, 2)


# --------------------------------------------------------------------------- funds
def _fund_day(conn, symbol: str, day: str, base: dict) -> dict:
    rows = [
        dict(r)
        for r in conn.execute(
            "SELECT ts, status, bid, ask, ref_close FROM ladder_snapshots "
            "WHERE trade_date = ? AND symbol = ? AND kind = 'tick' ORDER BY ts, id",
            (day, symbol),
        )
    ]
    ok = [r for r in rows if r["status"] == "ok" and r["bid"] is not None and r["ask"] is not None]
    refs = [r["ref_close"] for r in rows if r["ref_close"] is not None]
    out: dict = {
        "ref_close": refs[-1] if refs else None,
        "ticks": len(ok),
        "first_at": _hm(ok[0]["ts"]) if ok else None,
        "last_at": _hm(ok[-1]["ts"]) if ok else None,
        "low_ask": None,
        "low_at": None,
        "high_bid": None,
        "high_at": None,
        "last_bid": ok[-1]["bid"] if ok else None,
        "path": [],
        "gaps": _gaps(rows, day, base),
    }
    if ok:
        lo = min(ok, key=lambda r: (r["ask"], r["ts"]))
        hi = min(ok, key=lambda r: (-r["bid"], r["ts"]))
        out.update(low_ask=lo["ask"], low_at=_hm(lo["ts"]), high_bid=hi["bid"], high_at=_hm(hi["ts"]))
        buckets: dict[int, list[float]] = {}
        for r in ok:
            m = _minute(r["ts"])
            buckets.setdefault(m - m % PATH_MINUTES, []).append((r["bid"] + r["ask"]) / 2.0)
        out["path"] = [[_clock(m), round(sum(v) / len(v), 4)] for m, v in sorted(buckets.items())]
    return out


def _gaps(rows: list[dict], day: str, base: dict) -> list[dict]:
    """Stretches inside the hours with no usable quote: a run of ticks that recorded none
    (`no_quotes`), or no tick recorded at all for longer than `GAP_MINUTES` (`no_ticks`)."""
    start = hhmm_to_min(base["session_start"], 8 * 60 + 15)
    end = hhmm_to_min(base["session_end"], 20 * 60)
    gaps: list[dict] = []
    run: list[dict] = []

    def close_run():
        if run:
            gaps.append({"start": _hm(run[0]["ts"]), "end": _hm(run[-1]["ts"]), "kind": "no_quotes"})
            run.clear()

    prev_minute = None
    for r in rows:
        m = _minute(r["ts"])
        anchor = start if prev_minute is None else prev_minute
        if m - anchor > GAP_MINUTES:
            close_run()
            gaps.append({"start": _clock(anchor), "end": _clock(m), "kind": "no_ticks"})
        if r["status"] != "ok":
            run.append(r)
        else:
            close_run()
        prev_minute = m
    close_run()
    is_today = day == _et.today_iso()
    if rows and not is_today and end - (prev_minute or start) > GAP_MINUTES:
        gaps.append({"start": _clock(prev_minute or start), "end": _clock(end), "kind": "no_ticks"})
    if not rows and not is_today:
        gaps.append({"start": _clock(start), "end": _clock(end), "kind": "no_ticks"})
    return gaps


# --------------------------------------------------------------------------- fills
def _buy_basis(lot: dict) -> dict:
    """What a lot's level was worked from: chain's last lot, the session's n-th step (the lot id's
    count, `<arm>:<fund>:<session>:<n>`), or the previous close."""
    if lot["chained_from"] is not None:
        return {"basis": "last_lot", "step": None}
    try:
        n = int(str(lot["position_id"]).rsplit(":", 1)[-1])
    except ValueError:
        n = 1
    if lot["entry_rule"] in rules.STEP_RULES and n > 1:
        return {"basis": "session_step", "step": n}
    return {"basis": "prev_close", "step": None}


def _fills(lots: list[dict], day: str) -> list[dict]:
    groups: dict[tuple, dict] = {}
    for lot in lots:
        if lot["buy_session"] == day:
            key = ("buy", lot["buy_time"], lot["symbol"], lot["buy_price"])
            g = groups.setdefault(
                key,
                {
                    "side": "buy",
                    "at": lot["buy_time"],
                    "symbol": lot["symbol"],
                    "price": lot["buy_price"],
                    "lots": [],
                },
            )
            g["lots"].append(
                {
                    "arm": lot["arm"],
                    "position_id": lot["position_id"],
                    "shares": lot["quantity"],
                    "level": lot["buy_level"],
                    "anchor": lot["chained_from"],
                    "ref_close": lot["ref_close"],
                    **_buy_basis(lot),
                }
            )
        if lot["status"] == "closed" and lot["sell_session"] == day:
            key = ("sell", lot["sell_time"], lot["symbol"], lot["sell_price"])
            g = groups.setdefault(
                key,
                {
                    "side": "sell",
                    "at": lot["sell_time"],
                    "symbol": lot["symbol"],
                    "price": lot["sell_price"],
                    "lots": [],
                },
            )
            g["lots"].append(
                {
                    "arm": lot["arm"],
                    "position_id": lot["position_id"],
                    "shares": lot["quantity"],
                    "target": lot["target_price"],
                    "bought_price": lot["buy_price"],
                    "bought_session": lot["buy_session"],
                    "hold_days": lot["hold_days"],
                    "gross_pnl": lot["gross_pnl"],
                    "fees": lot["fees"],
                    "net_pnl": lot["net_pnl"],
                    "exit_reason": lot["exit_reason"],
                }
            )
    out = []
    for g in groups.values():
        if g["side"] == "buy":
            gap = any(g["price"] < round(x["level"], 2) for x in g["lots"])
        else:
            gap = any(x["target"] is not None and g["price"] > round(x["target"], 2) for x in g["lots"])
        out.append({**g, "time": _hm(g["at"]), "how": "gap" if gap else "crossed"})
    out.sort(key=lambda f: (f["at"], 0 if f["side"] == "sell" else 1, f["symbol"]))
    return out


# --------------------------------------------------------------------------- skips
SKIP_REASONS = (
    "name_cap_full",
    "arm_cap_full",
    "group_cap_full",
    "dollar_ceiling",
    "lot_too_small",
    paper_loop.HALF_DAY_REASON,
    "no_reference_close",
)


#: The arm's setting each cap skip names: lot counts, and the follower's dollar ceiling in dollars.
CAP_KEYS = {
    "name_cap_full": "max_open_lots",
    "arm_cap_full": "max_open_lots_total",
    "group_cap_full": "max_open_lots_per_group",
    "dollar_ceiling": "max_open_dollars",
}


def _skipped(conn, day: str, params: dict[str, dict], names: dict[str, dict]) -> list[dict]:
    """`params` are the arms'; a fund's own caps (`names`) are laid over them, as the loop reads them."""
    rows = conn.execute(
        "SELECT arm, symbol, reason, occurrences, first_ts, last_ts, detail FROM ladder_decisions "
        "WHERE trade_date = ? AND mode = 'entry' AND accepted = 0 ORDER BY first_ts, id",
        (day,),
    )
    groups: dict[tuple, dict] = {}
    for arm, symbol, reason, n, first, last, detail in rows:
        if reason not in SKIP_REASONS:
            continue
        try:
            d = json.loads(detail) if detail else {}
        except ValueError:
            d = {}
        p = paper_loop.name_params(params[arm], names.get(symbol, {})) if arm in params else {}
        cap_key = CAP_KEYS.get(reason)
        cap = p.get(cap_key) if cap_key else None
        key = (symbol, reason, _hm(first), _hm(last), d.get("level"), d.get("held"))
        g = groups.setdefault(
            key,
            {
                "symbol": symbol,
                "reason": reason,
                "from": _hm(first),
                "to": _hm(last),
                "level": d.get("level"),
                "held": d.get("held"),
                "cap": (cap if reason == "dollar_ceiling" else int(cap)) if cap is not None else None,
                # The follower's live caps: which correlated group was full, and the open lots' cost.
                "group": d.get("group"),
                "open_cost": d.get("open_cost"),
                "arms": [],
                "occurrences": 0,
            },
        )
        g["arms"].append(arm)
        g["occurrences"] = max(g["occurrences"], int(n or 0))
    return list(groups.values())


# --------------------------------------------------------------------------- arms
def _as_of_close(lots: list[dict], day: str) -> list[dict]:
    """The arm's lots as they stood at the session's close: bought by then, a sale after it undone."""
    out = []
    for lot in lots:
        if lot["buy_session"] > day:
            continue
        if lot["status"] == "closed" and (lot["sell_session"] or "") > day:
            lot = {**lot, "status": "open", "sell_time": None, "sell_session": None}
        out.append(lot)
    return out


def _arm_rows(
    lots_by_arm: dict[str, list[dict]], day: str, bids: dict, prev_day: str | None
) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for arm, lots in lots_by_arm.items():
        held = [lot for lot in _as_of_close(lots, day) if lot["status"] == "open"]
        sold = [lot for lot in lots if lot["status"] == "closed" and lot["sell_session"] == day]
        change = 0.0
        unmarked = 0
        for lot in held:
            bid = bids.get((day, lot["symbol"]))
            if bid is None:
                unmarked += 1
                continue
            now = rules.money(lot["quantity"], lot["buy_price"], bid)["gross_pnl"]
            before = 0.0
            if lot["buy_session"] < day:
                pb = bids.get((prev_day, lot["symbol"])) if prev_day else None
                if pb is None:
                    unmarked += 1
                    continue
                before = rules.money(lot["quantity"], lot["buy_price"], pb)["gross_pnl"]
            change += now - before
        out[arm] = {
            "arm": arm,
            "bought": sum(1 for lot in lots if lot["buy_session"] == day),
            "sold": len(sold),
            "gross_pnl": _round(sum(lot["gross_pnl"] or 0.0 for lot in sold)),
            "fees": _round(sum(lot["fees"] or 0.0 for lot in sold)),
            "net_pnl": _round(sum(lot["net_pnl"] or 0.0 for lot in sold)),
            "open_at_close": len(held),
            "marked_change": None if unmarked else _round(change),
            "unmarked": unmarked,
            "open_lots": [
                {
                    "position_id": lot["position_id"],
                    "symbol": lot["symbol"],
                    "shares": lot["quantity"],
                    "cost": lot["buy_price"],
                    "bought_session": lot["buy_session"],
                    "bid": bids.get((day, lot["symbol"])),
                }
                for lot in held
            ],
        }
    return out


def _next_buys(
    lots_by_arm: dict[str, list[dict]],
    params: dict[str, dict],
    funds: list[str],
    day: str,
    refs: dict[str, float | None],
    as_of: str | None = None,
    windows: dict[str, tuple] | None = None,
) -> dict[str, list[dict]]:
    """Per fund, each arm's next level for session `day`, folded by level, from the book as it stood
    at the close of `as_of` (by default `day` itself: the level resting at its close). For the next
    session, `as_of` is this one and `refs` its reference closes, so a session-rule arm starts again
    from its first step. An arm at its cap for the fund, or for all funds, gets no level and says
    which cap. A `close_reset` arm prices from its own window, `windows[symbol]` (close, session of
    that close, as `paper_loop.close_window` reads it), and counts the levels bought in that window."""
    out: dict[str, list[dict]] = {}
    for symbol in funds:
        rows: dict[tuple, dict] = {}
        for arm, p in params.items():
            at_close = _as_of_close(lots_by_arm.get(arm, []), as_of or day)
            lots = [lot for lot in at_close if lot["symbol"] == symbol]
            all_open = [lot for lot in at_close if lot["status"] == "open"]
            held = sum(1 for lot in lots if lot["status"] == "open")
            anchor = paper_loop.chain_anchor(lots) if p["entry"] == "chain" else None
            ref = refs.get(symbol)
            if p["entry"] == "close_reset":
                ref, window = (windows or {}).get(symbol, (None, None))
                bought_today = sum(1 for lot in lots if _window_of(lot) == window) if window else 0
            else:
                bought_today = sum(1 for lot in lots if lot["buy_session"] == day)
            if p["entry"] == "once" and bought_today:
                key = (None, "once_done", None)
            elif held >= int(p["max_open_lots"]):
                key = (None, "name_cap_full", int(p["max_open_lots"]))
            elif len(all_open) >= int(p["max_open_lots_total"]):
                key = (None, "arm_cap_full", int(p["max_open_lots_total"]))
            else:
                level = rules.buy_level(
                    p["entry"],
                    ref_close=ref,
                    last_buy=anchor,
                    drop=float(p["drop"]),
                    bought_today=bought_today,
                )
                if level is None:
                    key = (None, "no_reference_close", None)
                elif anchor is not None:
                    key = (level, "last_lot", anchor)
                elif p["entry"] in rules.STEP_RULES and bought_today:
                    key = (level, "session_step", bought_today + 1)
                else:
                    key = (level, "prev_close", ref)
            row = rows.setdefault(key, {"price": key[0], "basis": key[1], "arms": [], "held": held})
            if key[1] == "last_lot":
                row["anchor"] = key[2]
                opened = [lot for lot in lots if lot["status"] == "open"]
                row["oldest_open"] = opened[0]["buy_price"] if opened else None
                row["oldest_open_session"] = opened[0]["buy_session"] if opened else None
            elif key[1] == "session_step":
                row["step"] = key[2]
            elif key[1] in ("name_cap_full", "arm_cap_full"):
                row["cap"] = key[2]
            row["arms"].append(arm)
        out[symbol] = sorted(rows.values(), key=lambda r: (r["price"] is None, -(r["price"] or 0)))
    return out


def _window_of(lot: dict) -> str | None:
    """A lot's window: its id's third segment (`<arm>:<fund>:<window>:<n>`)."""
    parts = str(lot["position_id"]).rsplit(":", 2)
    return parts[1] if len(parts) == 3 else None


def _reset_windows(conn, config: dict, params: dict, funds: list[str], day: str) -> dict[str, tuple]:
    """Each fund's `close_reset` window as of `day`'s end (or now, while `day` runs), read without
    latching; empty when no arm runs the rule."""
    if not any(p["entry"] == "close_reset" for p in params.values()):
        return {}
    end = datetime.fromisoformat(day).replace(hour=20, tzinfo=_et.ET)
    when = min(_et.now_et(), end)
    cache = provider.stream_cache_path(config)
    return {s: paper_loop.close_window(conn, cache, s, when, latch=False) for s in funds}


# --------------------------------------------------------------------------- paper
def _on_fund(params: dict[str, dict], names: dict[str, dict], symbol: str) -> dict[str, dict]:
    """Each arm that buys `symbol`, with the fund's own sizes laid over it: a follower only its live funds."""
    return {
        arm: paper_loop.name_params(p, names[symbol])
        for arm, p in params.items()
        if "follows" not in p or symbol in p["funds"]
    }


def _twin_from(conn, twin: str | None) -> str | None:
    """The session `twin` joined: the first `arms` break that lists it (`paper_loop._note_followers`),
    or None when it never ticked."""
    if twin is None or not _has_table(conn, "measurement_breaks"):
        return None
    for row in db.measurement_breaks(conn):
        if row["key"] == "arms" and twin in (row["new_value"] or "").split(", "):
            return row["break_date"]
    return None


def paper_day(config: dict, conn, day: str | None = None) -> dict:
    all_days = sessions(conn)
    day = _pick_day(all_days, day)
    base = paper_loop.defaults(config)
    params = paper_loop.arms(config)
    names = stream_request.names(config)
    live_arm = str(live_gates.live_block(config).get("arm") or "").strip() or None
    lots = [dict(r) for r in conn.execute("SELECT * FROM ladder_positions ORDER BY buy_time, id")]
    funds_seen = sorted(
        {lot["symbol"] for lot in lots if lot["buy_session"] == day or lot["sell_session"] == day}
    )
    if _has_table(conn, "ladder_snapshots"):
        funds_seen += [
            r[0]
            for r in conn.execute("SELECT DISTINCT symbol FROM ladder_snapshots WHERE trade_date = ?", (day,))
        ]
    # The config's funds in its own order, then any the session traded that the config has dropped.
    funds = list(names) + sorted(set(funds_seen) - set(names))
    fund_days = (
        {s: _fund_day(conn, s, day, base) for s in funds} if _has_table(conn, "ladder_snapshots") else {}
    )
    refs = {s: f["ref_close"] for s, f in fund_days.items()}
    bids = analytics._session_bids(conn)
    prev_bid_days = sorted({d for d, _ in bids if d < day})
    prev_day = prev_bid_days[-1] if prev_bid_days else None
    arm_names = list(params)
    for lot in lots:
        if lot["arm"] not in arm_names:
            arm_names.append(lot["arm"])
    lots_by_arm: dict[str, list[dict]] = {a: [] for a in arm_names}
    for lot in lots:
        lots_by_arm[lot["arm"]].append(lot)
    touched = {
        a: v
        for a, v in lots_by_arm.items()
        if a in params or any(lot["buy_session"] == day or lot["sell_session"] == day for lot in v)
    }
    arm_rows = _arm_rows(touched, day, bids, prev_day)
    # Live's paper twin (the follower) leads from the session it joined: it trades what live trades.
    twin = paper_loop.twin_arm(config)
    joined = _twin_from(conn, twin)
    twin = twin if joined is not None and day >= joined and twin in arm_rows else None
    order = sorted(arm_rows, key=lambda a: (a != twin, a != live_arm, a not in params, arm_names.index(a)))
    next_buys, following, nxt = {}, {}, None
    traded = [s for s in funds if s in names]
    windows = _reset_windows(conn, config, params, traded, day)
    for symbol in traded:
        per = _on_fund(params, names, symbol)
        next_buys.update(_next_buys(lots_by_arm, per, [symbol], day, refs, windows=windows))
    next_refs: dict[str, float | None] = {}
    try:  # the next session is an extra: a read that fails here leaves it out, never the day
        nxt = _cal.next_trading_day(date.fromisoformat(day)).isoformat()
        next_refs = _next_refs(conn, config, traded, day, nxt)
        for symbol in traded:
            if next_refs.get(symbol) is not None:
                per = _on_fund(params, names, symbol)
                following.update(
                    _next_buys(lots_by_arm, per, [symbol], nxt, next_refs, as_of=day, windows=windows)
                )
    except Exception:  # noqa: BLE001
        following = {}
    ticks = conn.execute(
        "SELECT COUNT(*), MIN(ran_at), MAX(ran_at) FROM ladder_loop_iterations WHERE session_date = ?", (day,)
    ).fetchone()
    return {
        "ok": True,
        "mode": "paper",
        "date": day,
        "sessions": _stepper(all_days, day),
        "hours": {"start": base["session_start"], "end": base["session_end"]},
        "live_arm": live_arm,
        # The follower the page leads with, from the session it joined; null before it, or with none.
        "twin_arm": twin,
        "loop": {
            "ticks": int(ticks[0] or 0),
            "first_at": _epoch_hm(ticks[1]),
            "last_at": _epoch_hm(ticks[2]),
        },
        "funds": fund_days,
        "fills": _fills(lots, day),
        "skipped": _skipped(conn, day, params, names),
        # Each arm's own drop, so the page words the level it worked ("7% under") from the config.
        "drops": {arm: float(p["drop"]) for arm, p in params.items()},
        "arms": [
            arm_rows[a] | {"live": a == live_arm, "twin": a == twin, "enabled": a in params} for a in order
        ],
        "next_buys": next_buys,
        # The next session's levels once its reference close (this session's posted close) is known;
        # null until then. Each fund appears only once its own close has posted.
        "next_session": (
            {
                "date": nxt,
                # An early close takes no new lot, all day: its levels never rest.
                "half_day": _cal.is_early_close(date.fromisoformat(nxt)),
                "ref_closes": {s: v for s, v in next_refs.items() if v is not None},
                "buys": following,
            }
            if following
            else None
        ),
    }


def _next_refs(conn, config: dict, funds: list[str], day: str, nxt: str) -> dict[str, float | None]:
    """Each fund's reference close for session `nxt`: the last one its ticks recorded when the ledger
    holds that session already (what the loop traded from, the same pick as the day's own view), else
    the stream cache's posted close by the loop's own rule (`provider.reference_close`), but only once
    `day`'s close has passed, so a running intraday figure is never read as the close. None until then."""
    now = _et.now_et()
    closed = day < now.date().isoformat() or _et.minute_of_day(now) >= _et.close_min(date.fromisoformat(day))
    out: dict[str, float | None] = {}
    cache = provider.stream_cache_path(config)
    for symbol in funds:
        recorded = None
        if _has_table(conn, "ladder_snapshots"):
            row = conn.execute(
                "SELECT ref_close FROM ladder_snapshots WHERE trade_date = ? AND symbol = ? "
                "AND ref_close IS NOT NULL ORDER BY ts DESC, id DESC LIMIT 1",
                (nxt, symbol),
            ).fetchone()
            recorded = row[0] if row else None
        if recorded is None and closed:
            recorded = provider.reference_close(cache, symbol, date.fromisoformat(nxt))
        out[symbol] = recorded
    return out


def _epoch_hm(value) -> str | None:
    if value is None:
        return None
    try:
        from cherrypick.core.clock import ET

        return datetime.fromtimestamp(float(value), ET).strftime("%H:%M")
    except (TypeError, ValueError, OSError):
        return None


# --------------------------------------------------------------------------- live
def _intent(reason: str, detail: str | None, first: str, last: str, n: int) -> dict | None:
    m = INTENT.match(reason or "")
    if not m:
        return None
    try:
        d = json.loads(detail) if detail else {}
    except ValueError:
        d = {}
    validation = d.get("validation") if isinstance(d.get("validation"), dict) else None
    return {
        "kind": m.group(1),
        "side": m.group(2),
        "symbol": m.group(3),
        "client_id": m.group(4),
        "from": _hm(first),
        "to": _hm(last),
        "occurrences": int(n or 0),
        "shares": d.get("shares"),
        "limit": d.get("limit"),
        "tif": d.get("tif"),
        "why": d.get("reason"),
        "validated": None if validation is None else bool(validation.get("ok")),
    }


def _armed(events: list[dict]) -> dict:
    arms = [e for e in events if e.get("event") == "arm"]
    disarms = [e for e in events if e.get("event") == "disarm"]
    return {
        "armed_at": _hm(arms[0].get("at")) if arms else None,
        "armed_by": arms[0].get("actor") if arms else None,
        "disarmed_at": _hm(disarms[-1].get("at")) if disarms else None,
        "disarmed_by": disarms[-1].get("actor") if disarms else None,
        "disarm_reason": disarms[-1].get("reason") if disarms else None,
    }


def live_day(config: dict, live, paper, day: str | None = None) -> dict:
    """The live ledger's session (the latest it journaled when none is named), with paper's twin."""
    live_days = sorted(
        {r[0] for r in live.execute("SELECT DISTINCT trade_date FROM ladder_decisions")}
        | {r[0] for r in live.execute("SELECT DISTINCT session_date FROM ladder_loop_iterations") if r[0]}
    )
    day = _pick_day(live_days, day)
    today = _et.today_iso()
    block = live_gates.live_block(config)
    arm = str(block.get("arm") or "").strip() or live_gates.DEFAULT_ARM
    # Paper's twin: the follower while one runs (live's funds and limits), else live.arm's own arm.
    twin_arm = paper_loop.twin_arm(config) or arm
    pilot = sorted({str(f).strip().upper() for f in (block.get("symbols") or []) if str(f).strip()})
    rows = live.execute(
        "SELECT mode, symbol, reason, accepted, occurrences, first_ts, last_ts, detail FROM ladder_decisions "
        "WHERE trade_date = ? ORDER BY first_ts, id",
        (day,),
    ).fetchall()
    intents, blocked, alerts = [], [], []
    for mode, symbol, reason, _acc, n, first, last, detail in rows:
        if mode == "dry_run":
            it = _intent(reason, detail, first, last, n)
            if it:
                intents.append(it)
        elif mode == "blocked":
            blocked.append(
                {
                    "symbol": symbol,
                    "reason": reason,
                    "from": _hm(first),
                    "to": _hm(last),
                    "occurrences": int(n or 0),
                }
            )
        elif mode in ("alert", "refused", "positions", "split"):
            alerts.append(
                {
                    "mode": mode,
                    "symbol": symbol,
                    "reason": reason,
                    "from": _hm(first),
                    "occurrences": int(n or 0),
                }
            )
    lots = [
        dict(r)
        for r in live.execute(
            # Bought or sold this session, held now, or held through this session's close and sold later.
            "SELECT * FROM ladder_positions WHERE buy_session = ? OR sell_session = ? OR status = 'open' "
            "OR (buy_session <= ? AND sell_session > ?) ORDER BY buy_time, id",
            (day, day, day, day),
        )
    ]
    orders = (
        [
            dict(r)
            for r in live.execute(
                "SELECT client_id, side, symbol, shares, limit_price, time_in_force, state, filled_shares, "
                "fill_price, placed_at, ended_session FROM ladder_orders "
                "WHERE placed_session = ? OR ended_session = ? ORDER BY id",
                (day, day),
            )
        ]
        if _has_table(live, "ladder_orders")
        else []
    )
    sold = [lot for lot in lots if lot["status"] == "closed" and lot["sell_session"] == day]
    from cherrypick.ladder import live_tick  # lazily, as live_loop's --status does: files only

    checks = live_tick.read_checks()
    lows = {}
    for f in pilot:
        r = (
            paper.execute(
                "SELECT ask, ts FROM ladder_snapshots WHERE trade_date = ? AND symbol = ? AND status = 'ok' "
                "AND ask IS NOT NULL ORDER BY ask, ts LIMIT 1",
                (day, f),
            ).fetchone()
            if _has_table(paper, "ladder_snapshots")
            else None
        )
        lows[f] = {"low_ask": r[0], "low_at": _hm(r[1])} if r else {"low_ask": None, "low_at": None}
    twin = [
        dict(r)
        for r in paper.execute(
            "SELECT symbol, buy_session, sell_session, status, net_pnl FROM ladder_positions WHERE arm = ? "
            "AND (buy_session = ? OR sell_session = ?)",
            (twin_arm, day, day),
        )
        if r["symbol"] in pilot
    ]
    # Marks: the live loop stores no bid, so live's lots are marked at the paper loop's recorded bids, on
    # paper_day's basis (gross at the session's last bid; a held-over lot from the previous session's).
    bids = analytics._session_bids(paper)
    before = sorted({d for d, _ in bids if d < day})
    prev_day = before[-1] if before else None
    mine = _arm_rows({arm: lots}, day, bids, prev_day)[arm]
    twin_lots = [
        dict(r)
        for r in paper.execute(
            "SELECT * FROM ladder_positions WHERE arm = ? ORDER BY buy_time, id", (twin_arm,)
        )
        if r["symbol"] in pilot
    ]
    twin_marked = _arm_rows({twin_arm: twin_lots}, day, bids, prev_day)[twin_arm]["marked_change"]
    base = paper_loop.defaults(config)
    fund_days = (
        {f: _fund_day(paper, f, day, base) for f in pilot} if _has_table(paper, "ladder_snapshots") else {}
    )
    return {
        "ok": True,
        "mode": "live",
        "date": day,
        "sessions": _stepper(live_days, day),
        # Whether today is a session by the market's calendar, whatever the ledger holds for it yet: a page
        # reads the loop's closed state from this and the clock, never from "no row today".
        "today": {"date": today, "session": _cal.is_trading_day(date.fromisoformat(today))},
        "arm": arm,
        "funds": pilot,
        "dry_run": block.get("dry_run") is not False,
        # The window the live loop works in: its session start and its own disarm time.
        "hours": {
            "start": str(block.get("session_start") or paper_loop.defaults(config)["session_start"]),
            "end": str(block.get("disarm_at") or "20:00"),
        },
        "armed": _armed(_live.arm_events("ladder", date=day)),
        "intents": intents,
        "blocked": blocked,
        "alerts": alerts,
        "orders": orders,
        "fills": _fills(lots, day),
        "net": {
            "bought": sum(1 for lot in lots if lot["buy_session"] == day),
            "sold": len(sold),
            "gross_pnl": _round(sum(lot["gross_pnl"] or 0.0 for lot in sold)),
            "fees": _round(sum(lot["fees"] or 0.0 for lot in sold)),
            "net_pnl": _round(sum(lot["net_pnl"] or 0.0 for lot in sold)),
            "open_at_close": sum(
                1
                for lot in lots
                if lot["buy_session"] <= day
                and (lot["status"] == "open" or (lot["sell_session"] or "") > day)
            ),
            # Gross at the paper loop's recorded bids; None (with `unmarked`) where a held lot has none.
            "marked_change": mine["marked_change"],
            "unmarked": mine["unmarked"],
        },
        "open_lots": mine["open_lots"],
        # Each live fund through the session, from the paper loop's snapshots: the chart's path.
        "fund_days": fund_days,
        "paper_lows": lows,
        "paper_twin": {
            "arm": twin_arm,
            "bought": sum(1 for t in twin if t["buy_session"] == day),
            "sold": sum(1 for t in twin if t["sell_session"] == day),
            "net_pnl": _round(sum(t["net_pnl"] or 0.0 for t in twin if t["sell_session"] == day)),
            "marked_change": twin_marked,
        },
        # The positions cross-check only: what the page says about the broker. Cash stays in --status.
        "checks": {"positions": checks.get("positions")} if checks.get("date") == day else None,
    }


__all__ = ["GAP_MINUTES", "paper_day", "live_day", "sessions"]
