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
- **book** (on each arm, on the live day and on paper's twin): what it is worth at the session's close:
  the lots sold to date and their net, the open lots gross at the session's last bid, both fills' fees
  on them (`rules.money`, what a sale would book) and the total. It is the performance tab's `total`
  for that session. A held lot with no bid leaves the mark, the fees and the total None, counted in
  `unmarked`.
- **steps** (on each arm and on the live day): per fund, the next two prices it buys at, each with what
  keeps it from buying there (`waits`: a cap that only a sale frees, a lot too small, a half day), counting
  the steps before it as bought. On the live day a step with a working buy at the broker is `resting`.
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

from cherrypick.ladder import (
    analytics,
    db,
    live_account,
    live_db,
    live_gates,
    paper_loop,
    provider,
    rules,
    stream_request,
)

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
        p = paper_loop.name_params(params[arm], names.get(symbol, {}), symbol) if arm in params else {}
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
    lots_by_arm: dict[str, list[dict]], day: str, bids: dict, prev_day: str | None, gain=None
) -> dict[str, dict]:
    """`gain(arm, symbol)` is the gain an arm sells a fund at, for a past day's falling target."""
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
            # What the session's buys cost, sold since or not: cash out, so negative.
            "bought_value": _round(
                sum(lot["entry_value"] or 0.0 for lot in lots if lot["buy_session"] == day)
            ),
            "open_lots": [
                _open_row(
                    lot,
                    day,
                    bids.get((day, lot["symbol"])),
                    rules.GAIN if gain is None else gain(arm, lot["symbol"]),
                )
                for lot in held
            ],
            "book": _book(lots, day, bids),
        }
    return out


def _target_then(lot: dict, day: str, gain: float) -> float | None:
    """The lot's sell price on `day`. A `decay` target steps down with age and the ledger keeps only the
    latest, so a past day's is worked again from the rule and the arm's `gain` on the fund as it is set now;
    it is the stored one otherwise."""
    if lot["target_rule"] != "decay" or day >= _et.today_iso():
        return lot["target_price"]
    age = rules.age_days(date.fromisoformat(lot["buy_session"]), date.fromisoformat(day))
    return rules.target("decay", cost=lot["buy_price"], shares=lot["quantity"], age=age, gain=gain)


def _open_row(lot: dict, day: str, bid: float | None, gain: float = rules.GAIN) -> dict:
    return {
        "position_id": lot["position_id"],
        "symbol": lot["symbol"],
        "shares": lot["quantity"],
        "cost": lot["buy_price"],
        "bought_session": lot["buy_session"],
        "bought_time": _hm(lot["buy_time"]),
        "days": rules.age_days(date.fromisoformat(lot["buy_session"]), date.fromisoformat(day)),
        "target": _target_then(lot, day, gain),
        "bid": bid,
        # Gross at the bid, before any fee; None with no bid.
        "mark": None if bid is None else rules.money(lot["quantity"], lot["buy_price"], bid)["gross_pnl"],
    }


def _book(lots: list[dict], day: str, bids: dict) -> dict:
    """The arm's worth at `day`'s close, the way `performance._point` marks it (but a lot split since is on
    today's terms): sold lots' net to date plus what the open ones would net if sold at the session's last
    bid. None where a held lot has no bid."""
    sold = [x for x in lots if x["status"] == "closed" and (x["sell_session"] or "") <= day]
    held = [x for x in _as_of_close(lots, day) if x["status"] == "open"]
    marks = [
        rules.money(x["quantity"], x["buy_price"], bids[(day, x["symbol"])])
        for x in held
        if bids.get((day, x["symbol"])) is not None
    ]
    unmarked = len(held) - len(marks)
    net = _round(sum(x["net_pnl"] or 0.0 for x in sold))
    mark = None if unmarked else _round(sum(m["gross_pnl"] for m in marks))
    fees = None if unmarked else _round(-sum(m["fees"] for m in marks))
    return {
        "sold": len(sold),
        "sold_net": net,
        "open": len(held),
        "open_value": _round(sum(x["entry_value"] or 0.0 for x in held)),
        "mark": mark,
        "open_fees": fees,
        "total": None if mark is None or fees is None else _round(net + mark + fees),
        "unmarked": unmarked,
    }


def _entry_state(
    p: dict, lots: list[dict], symbol: str, day: str, refs: dict, windows: dict | None
) -> tuple[float | None, float | None, int]:
    """(reference close, chain's last lot, levels bought) that price an arm's next buy on a fund."""
    anchor = paper_loop.chain_anchor(lots) if p["entry"] == "chain" else None
    if p["entry"] == "close_reset":
        ref, window = (windows or {}).get(symbol, (None, None))
        return ref, anchor, sum(1 for lot in lots if _window_of(lot) == window) if window else 0
    return refs.get(symbol), anchor, sum(1 for lot in lots if lot["buy_session"] == day)


#: How many of an arm's coming buys the page lists per fund.
STEPS_AHEAD = 2


def _full(p: dict, symbol: str, held: list[tuple[str, float]], shares: int, price: float) -> str | None:
    """Which of the arm's limits one more lot would break, given `held` as (fund, cost), in the paper
    loop's own order (`paper_loop.run_once`); the group and dollar limits are its follower's. Live's own
    steps rest together, so only the fund's cap counts one (`_steps` has the account's)."""
    if "follows" in p and not live_gates.ladder(p, symbol)["enabled"]:
        return "ladder_off"
    if sum(1 for s, _ in held if s == symbol) >= int(p["max_open_lots"]):
        return "name_cap_full"
    if p.get("caps_on_fills"):
        return "lot_too_small" if shares < int(p["min_shares"]) else None
    if len(held) >= int(p["max_open_lots_total"]):
        return "arm_cap_full"
    for members in (p.get("correlated_groups") or {}).values():
        if symbol in members and sum(1 for s, _ in held if s in members) >= int(p["max_open_lots_per_group"]):
            return "group_cap_full"
    if shares < int(p["min_shares"]):
        return "lot_too_small"
    ceiling = p.get("max_open_dollars")
    if ceiling is not None and sum(c for _, c in held) + shares * price > float(ceiling) + 1e-9:
        return "dollar_ceiling"
    return None


def _steps(
    p: dict,
    lots: list[dict],
    symbol: str,
    day: str,
    refs: dict[str, float | None],
    *,
    as_of: str | None = None,
    windows: dict | None = None,
    ahead: int = STEPS_AHEAD,
) -> list[dict]:
    """The next `ahead` prices one arm buys `symbol` at in session `day`, from its book at the close
    of `as_of` (`day` by default): {price, shares, waits}. A step's `waits` counts the steps before it as
    bought. `once` has one step a session, and none once it has bought."""
    at_close = _as_of_close(lots, as_of or day)
    mine = [x for x in at_close if x["symbol"] == symbol]
    held = [(x["symbol"], x["quantity"] * x["buy_price"]) for x in at_close if x["status"] == "open"]
    ref, anchor, bought = _entry_state(p, mine, symbol, day, refs, windows)
    if p["entry"] == "once" and bought:
        return []
    half_day = _cal.is_early_close(date.fromisoformat(day))
    # Live's account caps count what is held now, never a step that rests: one answer for every step.
    full = p.get("caps_on_fills") and live_gates.over_cap({**p["account"], "symbols": p["funds"]}, held)
    out: list[dict] = []
    for k in range(1 if p["entry"] == "once" else ahead):
        price = rules.buy_level(
            p["entry"], ref_close=ref, last_buy=anchor, drop=float(p["drop"]), bought_today=bought + k
        )
        if price is None:
            break
        shares = rules.lot_shares(float(p["lot_dollars"]), price)
        waits = (
            paper_loop.HALF_DAY_REASON
            if half_day
            else _full(p, symbol, held, shares, price) or ("over_cap" if full else None)
        )
        out.append({"price": price, "shares": shares, "waits": waits})
        held.append((symbol, shares * price))
        if p["entry"] == "chain":
            anchor = price
    return out


def _limits(p: dict, per_fund: list[int]) -> dict:
    """The most lots an arm can hold open, and its dollar ceiling where it has one (live's, and its
    follower's). `per_fund` is each fund's own cap."""
    lots = min(int(p["max_open_lots_total"]), sum(per_fund))
    if "correlated_groups" in p:
        reach = live_gates.reachable_lots({**p, "symbols": p["funds"]})
        lots = lots if reach is None else len(reach)
    return {"lots": lots, "dollars": p.get("max_open_dollars")}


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
            ref, anchor, bought_today = _entry_state(p, lots, symbol, day, refs, windows)
            if "follows" in p and not live_gates.ladder(p, symbol)["enabled"]:
                key = (None, "ladder_off", None)
            elif p["entry"] == "once" and bought_today:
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
    """Each arm that buys `symbol` (`paper_loop.buys_fund`), with the fund's own sizes laid over it."""
    return {
        arm: paper_loop.name_params(p, names[symbol], symbol)
        for arm, p in params.items()
        if paper_loop.buys_fund(p, symbol)
    }


def _arm_limits(params: dict[str, dict], names: dict[str, dict], arm: str, held: list[dict]) -> dict | None:
    """An enabled arm's limits as the config sets them now; None for one it no longer runs. A lot still held
    (`held`) on a fund it no longer buys counts under its limit in all, as `held._room` reads it."""
    p = params.get(arm)
    if p is None:
        return None
    funds = p["funds"] if "follows" in p else [f for f in names if paper_loop.buys_fund(p, f)]
    out = _limits(p, [int(paper_loop.name_params(p, names.get(f, {}), f)["max_open_lots"]) for f in funds])
    unlisted = sum(1 for r in held if r["symbol"] not in funds)
    return {**out, "lots": min(int(p["max_open_lots_total"]), out["lots"] + unlisted)}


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
    known = stream_request.listed(config)

    def gain(arm: str, symbol: str) -> float:
        p = params.get(arm)
        return (
            rules.GAIN
            if p is None
            else float(paper_loop.name_params(p, known.get(symbol, {}), symbol)["gain"])
        )

    arm_rows = _arm_rows(touched, day, bids, prev_day, gain)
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
    steps: dict[str, dict[str, list[dict]]] = {a: {} for a in params}
    ahead: dict[str, dict[str, list[dict]]] = {a: {} for a in params}
    for symbol in traded:
        for arm, p in _on_fund(params, names, symbol).items():
            steps[arm][symbol] = _steps(p, lots_by_arm.get(arm, []), symbol, day, refs, windows=windows)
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
                for arm, p in per.items():
                    ahead[arm][symbol] = _steps(
                        p, lots_by_arm.get(arm, []), symbol, nxt, next_refs, as_of=day, windows=windows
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
        # As on the live read: whether the loop should be running today at all.
        "today": {
            "date": _et.today_iso(),
            "session": _cal.is_trading_day(date.fromisoformat(_et.today_iso())),
        },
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
        # The funds an arm buys and sells by their own drop and gain, where it has any.
        "levels": {arm: p["levels"] for arm, p in params.items() if "levels" in p},
        "arms": [
            arm_rows[a]
            | {
                "live": a == live_arm,
                "twin": a == twin,
                "enabled": a in params,
                # A one-lot-a-session arm that has bought: its steps are empty until the next session.
                "once_done": a in params and params[a]["entry"] == "once" and arm_rows[a]["bought"] > 0,
                "steps": steps.get(a, {}),
                "limits": _arm_limits(params, names, a, arm_rows[a]["open_lots"]),
            }
            for a in order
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
                "steps": ahead,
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


def _armed(events: list[dict], day: str) -> dict:
    """The arm `day` ran under, from ladder's whole arm journal (oldest first): the one given for it, or a
    standing one given earlier and not ended before it. More than one reads from the first one's start to
    the last one's end."""

    def end_of(i: int) -> dict | None:
        given = events[i].get("armed_for")
        return next(
            (e for e in events[i + 1 :] if e.get("event") == "disarm" and e.get("record_date") == given), None
        )

    def covers(e: dict, end: dict | None) -> bool:
        given = e.get("armed_for") or ""
        if given == day:
            return True
        return bool(e.get("persists")) and "" < given < day and (end is None or (end.get("at") or "") >= day)

    arms = [(e, end_of(i)) for i, e in enumerate(events) if e.get("event") == "arm"]
    arms = [(e, end) for e, end in arms if covers(e, end)]
    first, end = (arms[0][0], arms[-1][1] or {}) if arms else ({}, {})
    return {
        "armed_at": _hm(first.get("at")),
        # A standing arm is given on one day and can end on another, neither of them this session.
        "armed_on": (first.get("at") or "")[:10] or None,
        "armed_by": first.get("actor"),
        "disarmed_at": _hm(end.get("at")),
        "disarmed_on": (end.get("at") or "")[:10] or None,
        "disarmed_by": end.get("actor"),
        "disarm_reason": end.get("reason"),
    }


def live_start(live) -> str | None:
    """The session of live's first order at the broker, or of its first lot; None before either."""
    first = live.execute("SELECT MIN(buy_session) FROM ladder_positions").fetchone()[0]
    if _has_table(live, "ladder_orders"):
        sent = live.execute("SELECT MIN(placed_session) FROM ladder_orders").fetchone()[0]
        first = min((d for d in (first, sent) if d is not None), default=None)
    return first


def _live_params(config: dict) -> dict | None:
    """What live trades by, as one arm's params: `live.arm`'s rule under the live block's funds, size and
    limits (`paper_loop.follower_params`, the one place that joins them); None when they do not resolve."""
    try:
        return paper_loop.follower_params(config, "live", {}) | {"caps_on_fills": True}
    except ValueError:
        return None


def _live_refs(live, p: dict, funds: dict, day: str) -> dict[str, float | None]:
    """Each live fund's reference close for `day`: the one live latched, else the one paper recorded."""
    latched = _has_table(live, "ladder_reference_latches")
    return {
        f: (live_db.reference_latch(live, f, day) if latched else None)
        or (funds.get(f) or {}).get("ref_close")
        for f in p["funds"]
    }


def live_on(p: dict, symbol: str) -> dict:
    """Live's params for one symbol, its own size and depth where its ladder sets one. `account` is what every
    symbol shares, for the caps: the largest lot is read from it, never from this symbol's own."""
    return paper_loop.name_params(p, {}, symbol) | {"account": p}


def live_limits(p: dict) -> dict:
    return _limits(p, [int(live_on(p, f)["max_open_lots"]) for f in p["funds"]])


def _live_steps(config: dict, live, lots: list[dict], funds: dict, orders: list[dict], day: str) -> dict:
    """Live's next buys: the steps from the reference close it latched for the session (paper's recorded
    one where it latched none), each marked `resting` where a working buy at that price is at the broker;
    and its limits."""
    p = _live_params(config)
    if p is None:
        return {"steps": {}, "limits": None, "params": None}
    refs = _live_refs(live, p, funds, day)
    working = {
        (o["symbol"], round(o["limit_price"], 2)) for o in orders if o["working"] and o["side"] == "buy"
    }
    steps = {
        f: [{**s, "resting": (f, s["price"]) in working} for s in _steps(live_on(p, f), lots, f, day, refs)]
        for f in p["funds"]
    }
    return {"steps": steps, "limits": live_limits(p), "params": p}


def _live_next(config: dict, paper, p: dict, lots: list[dict], day: str) -> dict | None:
    """The next session's live steps, from this close; None until the close posts, or on a failed read."""
    try:
        nxt = _cal.next_trading_day(date.fromisoformat(day)).isoformat()
        refs = {f: v for f, v in _next_refs(paper, config, p["funds"], day, nxt).items() if v is not None}
        if not refs:
            return None
        return {
            "date": nxt,
            "half_day": _cal.is_early_close(date.fromisoformat(nxt)),
            "ref_closes": refs,
            "steps": {f: _steps(live_on(p, f), lots, f, nxt, refs, as_of=day) for f in refs},
        }
    except Exception:  # noqa: BLE001 - the next session is an extra: its failure never costs the day
        return None


def _same(mine: list[dict], theirs: list[dict], day: str) -> dict:
    """Whether live and its twin bought, sold and hold the same lots (fund and shares), and at the same
    prices. Two lots of one session are matched by what they are, never by their ids."""

    def shape(rows: list[dict], priced: bool) -> list[list[tuple]]:
        def of(x: dict, price) -> tuple:
            return (x["symbol"], x["quantity"], round(price or 0.0, 2) if priced else None)

        return [
            sorted(of(x, x["buy_price"]) for x in rows if x["buy_session"] == day),
            sorted(
                of(x, x["sell_price"]) for x in rows if x["status"] == "closed" and x["sell_session"] == day
            ),
            sorted(of(x, x["buy_price"]) for x in _as_of_close(rows, day) if x["status"] == "open"),
        ]

    return {
        "lots": shape(mine, False) == shape(theirs, False),
        "prices": shape(mine, True) == shape(theirs, True),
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
                "fill_price, placed_at, ended_session, final != 1 AS working FROM ladder_orders "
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
    twin_row = _arm_rows({twin_arm: twin_lots}, day, bids, prev_day)[twin_arm]
    # The book needs every live lot, sold ones included; `lots` above holds the session's own.
    every = [dict(r) for r in live.execute("SELECT * FROM ladder_positions ORDER BY buy_time, id")]
    base = paper_loop.defaults(config)
    fund_days = (
        {f: _fund_day(paper, f, day, base) for f in pilot} if _has_table(paper, "ladder_snapshots") else {}
    )
    ahead = _live_steps(config, live, every, fund_days, orders, day)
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
        "armed": _armed(_live.arm_events(live_account.live_key()), day),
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
            "bought_value": mine["bought_value"],
        },
        "book": _book(every, day, bids),
        "steps": ahead["steps"],
        "limits": ahead["limits"],
        "next_session": (
            None if ahead["params"] is None else _live_next(config, paper, ahead["params"], every, day)
        ),
        "open_lots": mine["open_lots"],
        # Each live fund through the session, from the paper loop's snapshots: the chart's path.
        "fund_days": fund_days,
        "paper_lows": lows,
        "paper_twin": {
            "arm": twin_arm,
            "bought": sum(1 for t in twin if t["buy_session"] == day),
            "sold": sum(1 for t in twin if t["sell_session"] == day),
            "net_pnl": _round(sum(t["net_pnl"] or 0.0 for t in twin if t["sell_session"] == day)),
            "marked_change": twin_row["marked_change"],
            "book": twin_row["book"],
            "same": _same(every, twin_lots, day),
        },
        # The positions cross-check only: what the page says about the broker. Cash stays in --status.
        "checks": {"positions": checks.get("positions")} if checks.get("date") == day else None,
    }


__all__ = ["GAP_MINUTES", "paper_day", "live_day", "live_start", "sessions"]
