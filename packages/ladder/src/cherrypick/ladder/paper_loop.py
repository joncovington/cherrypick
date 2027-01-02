"""Paper session driver: sell each lot that reached its target, then buy the lots the rule allows.

Everything decided is decided by `rules.py`; this layer reads the cache and persists what came back.
No network, no broker, no model call on this path. The supervisor drives `--once` every 60 s on
trading days; one `run_once`, inside the trading hours (`session_start` to `session_end`, ET):

For each enabled arm and each fund, against one usable quote:

1. **Sell.** Each open lot's target is worked out for today (`rules.target`); a bid at or over it
   sells the lot (`rules.sell_fill`: the target when the bid crossed it since the last tick, the
   bid on a gap). The lot's lowest bid seen is kept.
2. **Buy.** The next lot's level is `rules.buy_level`; an ask at or under it buys a lot sized at
   the level (`rules.buy_fill`: the level when the ask crossed it since the last tick, the ask on
   a gap). The lot's cost is its fill. `chain` and
   `session` keep going while the ask is under each next level and slots remain; `once` buys at
   most one lot a session. A lot sold this tick frees its slot now, as a live account's would.

A fund with no usable quote, or no posted reference close, does nothing that tick and says so.

**An arm's own funds.** An arm may hold `symbols`, the funds it buys (`arm_symbols`); with none it buys every
fund in `names`. A lot it holds on any other fund, one switched off (`enabled: false`) or taken out of
`names` included, is still marked and sold. Paper only: live and its follower buy the live block's symbols.

**A fund's own levels.** An arm may hold `levels`, its own drop and gain for a fund (`fund_levels`): on that
fund it buys and sells by them, and everywhere else by its own. Paper only: an arm a live block names takes
none (`live_arm_names`), so what live trades by is never a fund's own.

**`close_reset`** (paper only) prices from the latest regular close instead (`close_window`): the
session's own `day_close`, latched at the first tick at or after its close and held until the next
close is latched; while the next is not posted, the old one stands. Its window, and so its count of
levels and its lots' ids, runs from that close to the next. Every other arm keeps the reference close.

**The follower.** An arm whose block is only `follows_live: true` has no settings of its own: each
tick it takes the rule of the arm `live.arm` names and the live block's funds, lot size, caps and
buy window (`follower_params`), each symbol's own size and depth where its live ladder sets one, so its
book is paper's twin of what live trades. It refuses on live's group cap and dollar ceiling as well as
paper's two caps, a lot at a time as its price is reached, so it never passes one. Live rests its buys and
cancels them all once its largest lot would not fit or one group is full, where the follower refuses only
what does not fit, so near a cap the two can differ. It cannot
mirror settled cash, the drawdown breaker on the live mark, broker fills, the halt flag or whether live is
armed: it trades every session.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from datetime import date, datetime

from cherrypick.core import calendar as _cal
from cherrypick.core import config as _cfg
from cherrypick.core import home as _home
from cherrypick.core import logs as _logs
from cherrypick.core import looplock
from cherrypick.core.clock import ET, close_min, hhmm_to_min, minute_of_day, now_et

from cherrypick.ladder import cli as climod
from cherrypick.ladder import db, live_account, live_gates, provider, rules, stream_request

DEFAULTS = {
    "lot_dollars": 1000.0,
    "min_shares": 3,
    "max_open_lots": 3,
    "max_open_lots_total": 6,
    "drop": rules.DROP,
    "gain": rules.GAIN,
    "max_quote_age_seconds": 120,
    "session_start": "08:15",
    "session_end": "20:00",
}

#: Why an arm takes no new lot on an early close; the same word meic, earnings, weeklyput and
#: automations record.
HALF_DAY_REASON = "half_day_no_entries"

_logger = logging.getLogger("ladder_paper_loop")


def log_file():
    return _home.logs_dir("ladder") / "ladder_paper.log"


def _log(message: str) -> None:
    _logs.configure(_logger, log_file())
    _logger.info(message)


def _loop_lock_path() -> str:
    return os.path.join(os.path.dirname(db.resolve_path()), "paper_loop.lock")


# --------------------------------------------------------------------------- config
def defaults(config: dict) -> dict:
    return {**DEFAULTS, **_cfg.section(config, "defaults", label="ladder", log=_log)}


def arm_params(config: dict, arm: str, block: dict) -> dict:
    """One arm's params: the defaults with its own block laid over them. Raises ValueError when its
    entry or target rule is not one the rules know, as `arms` skips it; the one test of an arm's
    block, so the console's word on whether an arm runs (`armwords`) is the loop's own. `symbols` is there
    only where the arm lists its funds (`arm_symbols`), and `levels` only where it sets one of its funds'
    own (`fund_levels`)."""
    p = {**defaults(config), **{k: v for k, v in block.items() if not k.startswith("_")}, "arm": arm}
    for key in ("levels", "symbols"):  # only the arm's own block holds them, and never unread into the params
        p.pop(key, None)
    if p.get("entry") not in rules.ENTRY_RULES or p.get("target") not in rules.TARGET_RULES:
        raise ValueError(f"entry {p.get('entry')!r} / target {p.get('target')!r} not a known rule")
    if "symbols" in block:
        try:
            p["symbols"] = arm_symbols(config, block["symbols"])
        except ValueError as exc:
            if arm not in live_arm_names(config):
                raise
            # Live reads its rule through this arm: a slip in paper's list may not stop the live tick.
            _log(f"arm {arm}: {exc}; not read, a live block names this arm; paper buys every fund on it")
    if "levels" in block:
        if arm in live_arm_names(config):
            _log(f"arm {arm}: levels not read, a live block names this arm; every fund takes its own rule")
        elif own := fund_levels(config, p, block["levels"]):
            p["levels"] = own
    return p


def live_arm_names(config: dict) -> set[str]:
    """Every arm a live block names: the main account's and each `live_accounts` entry's."""
    further = config.get("live_accounts")
    blocks = [config.get("live"), config.get(live_account.MAIN_BLOCK)]
    blocks += further.values() if isinstance(further, dict) else []
    return {str(b.get("arm") or "").strip() for b in blocks if isinstance(b, dict)} - {""}


def arm_symbols(config: dict, symbols) -> list[str]:
    """The funds an arm's `symbols` lists, in the order of `names`. Raises ValueError unless it is a list of
    one or more of them. A fund switched off may be listed: the arm buys none of it, and sells what it
    holds."""
    if not isinstance(symbols, list) or not symbols:
        raise ValueError("symbols is not a list of one or more funds")
    known = stream_request.listed(config)
    want = [s.strip().upper() if isinstance(s, str) else s for s in symbols]
    outside = [str(s) for s in want if not isinstance(s, str) or s not in known]
    if outside:
        raise ValueError(f"symbols {', '.join(outside)} not in names")
    return [f for f in known if f in want]


def buys_fund(params: dict, symbol: str) -> bool:
    """Whether the arm's own list takes in this fund: a follower's live funds, an arm's `symbols`, or every
    fund for an arm with no list."""
    funds = params["funds"] if "follows" in params else params.get("symbols")
    return funds is None or symbol in funds


def live_rule(params: dict) -> dict:
    """An arm's params as live reads them: the funds it buys are paper's alone."""
    return {k: v for k, v in params.items() if k != "symbols"}


#: What a fund may set for itself in an arm's `levels`.
LEVEL_KEYS = ("drop", "gain")


def fund_levels(config: dict, params: dict, levels) -> dict[str, dict[str, float]]:
    """{fund: {drop, gain}} for each of the arm's funds its `levels` names, a key it leaves out read from
    the arm. A fund whose two are the arm's own is left out: it changes nothing. Raises ValueError on any
    other shape: a fund priced by a guess would buy at the wrong level."""
    if not isinstance(levels, dict):
        raise ValueError("levels is not an object of fund to {drop, gain}")
    try:
        flat = {k: float(params[k]) for k in LEVEL_KEYS}
    except (TypeError, ValueError) as exc:
        raise ValueError(f"levels needs the arm's own drop and gain as numbers ({exc})") from exc
    out = {}
    for fund, own in levels.items():
        if str(fund).startswith("_"):
            continue
        if not isinstance(own, dict):
            raise ValueError(f"levels.{fund} is not an object with drop or gain")
        own = {k: v for k, v in own.items() if not str(k).startswith("_")}
        for key, value in own.items():
            if key not in LEVEL_KEYS:
                raise ValueError(f"levels.{fund}.{key} is not drop or gain")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < 1:
                raise ValueError(f"levels.{fund}.{key} {value!r} is not a number between 0 and 1")
        out[str(fund).strip().upper()] = {k: float(own.get(k, flat[k])) for k in LEVEL_KEYS}
    mine = [f for f in stream_request.listed(config) if f in out and buys_fund(params, f)]
    return {f: out[f] for f in mine if out[f] != flat}


def unread_levels(config: dict) -> list[str]:
    """For `cli check`: each arm whose `levels` names a fund its `symbols` leaves out, in words."""
    out = []
    for arm, p in arms(config).items():
        levels = (_cfg.registry(config, label="ladder", log=_log).get(arm) or {}).get("levels")
        if "symbols" not in p or not isinstance(levels, dict):
            continue
        over = sorted(
            {str(f).strip().upper() for f in levels if not str(f).startswith("_")} - set(p["symbols"])
        )
        if over:
            out.append(
                f"arm {arm}: levels for {', '.join(over)} are not read, its symbols leave "
                f"{'it' if len(over) == 1 else 'them'} out; a lot it holds there sells at the arm's own gain"
            )
    return out


def skipped_arms(config: dict) -> list[str]:
    """For `cli check`: each enabled arm the loop cannot read, and why. It buys nothing, and nothing it holds
    is marked or sold."""
    out = []
    for arm, block in _declared(config).items():
        if is_follower(block):
            continue
        try:
            arm_params(config, arm, block)
        except ValueError as exc:
            out.append(
                f"arm {arm}: {exc}; it is skipped, and the lots it holds are not sold until this is mended"
            )
    return out


#: The keys a follower's block may hold; any other is a hand-kept value the follower would not read.
FOLLOWER_KEYS = frozenset({"enabled", "follows_live"})


def is_follower(block) -> bool:
    """A block that follows the live block (`follows_live: true`) rather than holding a rule."""
    return isinstance(block, dict) and block.get("follows_live") is True


def _declared(config: dict) -> dict[str, dict]:
    """Every enabled arm's block, in the registry's order. A follower follows the main account, so a
    further real account's config (`live_account.config_view`) has none."""
    out = {}
    for arm, block in _cfg.registry(config, label="ladder", log=_log).items():
        block = block or {}
        if live_account.MAIN_BLOCK in config and is_follower(block):
            continue
        if str(arm).startswith("_") or block.get("enabled", True) is False:
            continue
        out[arm] = block
    return out


def _rule_arms(config: dict, declared: dict[str, dict]) -> dict[str, dict]:
    out = {}
    for arm, block in declared.items():
        if is_follower(block):
            continue
        try:
            out[arm] = arm_params(config, arm, block)
        except ValueError as exc:
            _log(f"arm {arm}: {exc}; skipped")
    return out


def follower_params(config: dict, arm: str, block: dict, rule_arms: dict[str, dict] | None = None) -> dict:
    """A follower's params, from the live block as it reads now: the rule of the arm `live.arm` names
    (entry, target, drop, gain, min_shares), the live funds, lot size, caps and buy window, and what each
    symbol's ladder sets for itself (`ladders`, only when one does). Raises
    ValueError, with why, when it cannot follow: no live block, invalid live limits, a `live.arm` that
    is not an enabled rule arm, live funds outside `names`, or a value of its own in the block."""
    own = sorted(k for k in block if not str(k).startswith("_") and k not in FOLLOWER_KEYS)
    if own:
        raise ValueError(
            f"a follower takes its settings from the live block; it does not read {', '.join(own)}"
        )
    live = live_gates.live_block(config)
    if not live:
        raise ValueError("no live block to follow")
    problems = live_gates.limit_problems(live)
    if problems:
        raise ValueError(f"the live limits are not valid: {problems[0]}")
    if rule_arms is None:
        rule_arms = _rule_arms(config, _declared(config))
    live_arm = str(live.get("arm") or "").strip()
    if not live_arm:
        raise ValueError("live.arm is not set")
    if live_arm not in rule_arms:
        raise ValueError(f"live.arm {live_arm!r} is not an enabled arm with a rule of its own")
    raw = live.get("symbols")
    funds = (
        [str(s).strip().upper() for s in raw if isinstance(s, str) and s.strip()]
        if isinstance(raw, list)
        else []
    )
    if not funds:
        raise ValueError("live.symbols is empty")
    names = stream_request.names(config)
    outside = [f for f in funds if f not in names]
    if outside:
        raise ValueError(f"live.symbols {', '.join(outside)} not in names")
    groups = {
        str(g): [str(m).strip().upper() for m in members]
        for g, members in (live.get("correlated_groups") or {}).items()
        if not str(g).startswith("_")
    }
    own = live_gates.own_settings(live)
    return {
        **live_rule(rule_arms[live_arm]),
        "arm": arm,
        "follows": live_arm,
        "funds": funds,
        "lot_dollars": float(live["lot_dollars"]),
        "max_open_lots": int(live["max_open_lots"]),
        "max_open_lots_total": int(live["max_open_lots_total"]),
        "max_open_lots_per_group": int(live["max_open_lots_per_group"]),
        "correlated_groups": groups,
        "max_open_dollars": float(live["max_open_dollars"]),
        "buy_start": str(live["session_start"]),
        "buy_end": str(live["disarm_at"]),
        **({"ladders": own} if own else {}),
    }


def arms(config: dict) -> dict[str, dict]:
    """{arm: params} for every enabled arm, in the registry's order: each rule arm with its entry and
    target rule checked, and each follower resolved from the live block (`follower_params`). An arm
    that does not resolve is skipped and logged."""
    declared = _declared(config)
    rules_ = _rule_arms(config, declared)
    out = {}
    for arm, block in declared.items():
        if not is_follower(block):
            if arm in rules_:
                out[arm] = rules_[arm]
            continue
        try:
            out[arm] = follower_params(config, arm, block, rules_)
        except ValueError as exc:
            _log(f"arm {arm}: {exc}; skipped")
    return out


def twin_arm(config: dict) -> str | None:
    """The follower that runs now (the first, in the registry's order), or None: the paper arm the
    live readers pair against."""
    return next((a for a, p in arms(config).items() if "follows" in p), None)


def config_steps(config: dict) -> None:
    """Every read of the config a tick makes, run at once, so `cli check` can say ahead of the open
    whether a tick would stop on it. Kept here, beside `run_once`: a config read added to the tick
    belongs here too. Raises what the tick would raise; logs through `_log` as the tick does."""
    base = defaults(config)
    in_hours(now_et(), base)
    float(base["max_quote_age_seconds"])
    armset = arms(config)
    for symbol, spec in stream_request.names(config).items():
        for params in armset.values():
            name_params(params, spec, symbol)


#: The settings a fund may set for itself, laid over every arm's.
FUND_KEYS = ("lot_dollars", "min_shares", "max_open_lots")


def name_params(params: dict, spec: dict, symbol: str) -> dict:
    """An arm's params on one fund: the fund's own lot size and cap laid over them, and the arm's own drop and
    gain for that fund (`levels`). A follower takes none of these: its sizes are live's, each symbol's own
    where its live ladder sets one."""
    if "follows" in params:
        sizes = live_gates.ladder(params, symbol)
        return {**params, "lot_dollars": sizes["lot_dollars"], "max_open_lots": sizes["max_open_lots"]}
    own = params.get("levels", {}).get(symbol, {})
    return {**params, **{k: v for k, v in spec.items() if k in FUND_KEYS}, **own}


def buys_here(params: dict, symbol: str, when: datetime) -> bool:
    """Whether the arm may buy this fund now: a rule arm its own funds, a follower only its live funds whose
    ladder is on, inside live's window."""
    if "follows" not in params:
        return buys_fund(params, symbol)
    window = {"session_start": params["buy_start"], "session_end": params["buy_end"]}
    on = buys_fund(params, symbol) and live_gates.ladder(params, symbol)["enabled"]
    return on and in_hours(when, window)


def in_hours(when: datetime, params: dict) -> bool:
    m = minute_of_day(when)
    return (
        hhmm_to_min(params["session_start"], 8 * 60 + 15) <= m < hhmm_to_min(params["session_end"], 20 * 60)
    )


# --------------------------------------------------------------------------- close_reset's window
def _latest_closed(when: datetime) -> date:
    """The latest session whose regular close has passed at `when` (13:00 on an early close)."""
    today = when.astimezone(ET).date()
    if _cal.is_trading_day(today) and minute_of_day(when) >= close_min(today):
        return today
    return _cal.previous_trading_day(today)


def close_window(conn, cache_path: str, symbol: str, when: datetime, *, latch: bool = True):
    """`close_reset`'s reference and window at `when`: (close, session of that close), or (None, None).

    The latest closed session's latch, else the one before it (an unposted close keeps the old levels).
    A session without a latch is latched from the cache's own `day_close` when it has one: on its
    own day that is the first read at or after the close, a running figure held as read; on a later
    day the settled close. A latch on a session before today is compared with the cache's close as
    it stands (`posted_close`). `latch=False` reads without writing, for the status and day views."""
    today = when.astimezone(ET).date()
    stamp = when.astimezone(ET).isoformat(timespec="seconds")
    last = _latest_closed(when)
    for session in (last, _cal.previous_trading_day(last)):
        key = session.isoformat()
        row = db.close_latch(conn, symbol, key) if _has_latches(conn) else None
        cached = provider.day_close(cache_path, symbol, session)
        if row is None and cached is not None:
            if not latch:
                return cached, key
            db.save_close_latch(conn, symbol, key, cached, stamp)
            row = db.close_latch(conn, symbol, key)
        if row is not None:
            if latch and session < today and cached is not None and row["posted_close"] != cached:
                db.save_posted_close(conn, symbol, key, cached)
            return float(row["close"]), key
    return None, None


def _has_latches(conn) -> bool:
    return (
        conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'ladder_close_latches'").fetchone() is not None
    )


# --------------------------------------------------------------------------- the chain anchor
def chain_anchor(lots: list[dict]) -> float | None:
    """The last lot bought since this arm last held nothing on the fund, while it still holds one;
    else None. Item 26's `chain`: a sold lot does not move the anchor, an empty book resets it.
    At one instant a sale comes first: a tick sells before it buys."""
    events = []
    for lot in lots:
        events.append((lot["buy_time"], 1, "buy", lot["buy_price"]))
        if lot["status"] == "closed" and lot.get("sell_time"):
            events.append((lot["sell_time"], 0, "sell", None))
    held, anchor = 0, None
    for _, _, kind, price in sorted(events, key=lambda e: (e[0], e[1])):
        if kind == "buy":
            held += 1
            anchor = price
        else:
            held -= 1
            if held <= 0:
                held, anchor = 0, None
    return anchor if held > 0 else None


def _all_lots(conn, arm: str, symbol: str) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM ladder_positions WHERE arm = ? AND symbol = ? ORDER BY buy_time, id", (arm, symbol)
        )
    ]


def _previous_quote(conn, symbol: str, today: date) -> dict:
    """The fund's last usable quote earlier this session ({prev_bid, prev_ask}, None on the first):
    what tells a price that crossed a level between ticks from one that gapped through it."""
    row = conn.execute(
        "SELECT bid, ask FROM ladder_snapshots WHERE symbol = ? AND trade_date = ? AND kind = 'tick' "
        "AND status = 'ok' ORDER BY id DESC LIMIT 1",
        (symbol, today.isoformat()),
    ).fetchone()
    return {"prev_bid": row[0] if row else None, "prev_ask": row[1] if row else None}


# --------------------------------------------------------------------------- sell
def run_sells(conn, p: dict, symbol: str, q: dict, *, today: date, stamp: str) -> int:
    sold = 0
    now = stamp
    for lot in db.open_lots(conn, p["arm"], symbol):
        age = rules.age_days(date.fromisoformat(lot["buy_session"]), today)
        tgt = rules.target(
            p["target"], cost=lot["buy_price"], shares=lot["quantity"], age=age, gain=float(p["gain"])
        )
        update = {
            "position_id": lot["position_id"],
            "target_price": tgt,
            "target_stage": rules.target_stage(p["target"], age),
            "last_bid": q["bid"],
            "last_mark_time": now,
        }
        if lot["low_bid"] is None or q["bid"] < lot["low_bid"]:
            update.update(low_bid=q["bid"], low_bid_time=now)
        if q["bid"] >= tgt:
            fill = rules.sell_fill(tgt, q["bid"], q.get("prev_bid"))
            m = rules.money(lot["quantity"], lot["buy_price"], fill)
            update.update(
                status="closed",
                sell_price=fill,
                sell_session=today.isoformat(),
                sell_time=now,
                sell_bid=q["bid"],
                sell_ask=q["ask"],
                exit_reason=f"target_{update['target_stage']}",
                hold_days=age,
                **{k: v for k, v in m.items() if k != "entry_value"},
            )
            db.record_decision(
                conn,
                trade_date=today.isoformat(),
                arm=p["arm"],
                symbol=symbol,
                mode="exit",
                reason=update["exit_reason"],
                accepted=True,
                detail=json.dumps(
                    {"lot": lot["position_id"], "price": fill, "target": tgt, "net": m["net_pnl"]}
                ),
            )
            _log(
                f"{p['arm']} {symbol}: sold {lot['quantity']} at {fill:.2f} (target {tgt:.2f}, "
                f"bought {lot['buy_price']:.2f} {lot['buy_session']}, day {age}), net {m['net_pnl']:.2f}"
            )
            sold += 1
        db.save_position(conn, update)
    return sold


# --------------------------------------------------------------------------- buy
def _refuse(conn, p: dict, symbol: str, today: date, reason: str, detail=None) -> None:
    db.record_decision(
        conn,
        trade_date=today.isoformat(),
        arm=p["arm"],
        symbol=symbol,
        mode="entry",
        reason=reason,
        accepted=False,
        detail=json.dumps(detail, default=str) if detail is not None else None,
    )


def _group_full(conn, p: dict, symbol: str) -> dict | None:
    """The first correlated group holding `symbol` that is at the follower's group cap, or None.
    Live's own count (`live_gates.over_cap`): open lots across the group's funds."""
    cap = int(p["max_open_lots_per_group"])
    open_by_fund: dict[str, int] = {}
    for lot in db.open_lots(conn, p["arm"]):
        open_by_fund[str(lot["symbol"]).upper()] = open_by_fund.get(str(lot["symbol"]).upper(), 0) + 1
    for name, members in p["correlated_groups"].items():
        if symbol in members:
            held = sum(open_by_fund.get(m, 0) for m in members)
            if held >= cap:
                return {"group": name, "held": held}
    return None


def run_buys(
    conn,
    p: dict,
    symbol: str,
    q: dict,
    ref: float | None,
    *,
    today: date,
    stamp: str,
    window: str | None = None,
) -> int:
    """`window` is `close_reset`'s (the session of the close `ref` is): its count and its lots' ids."""
    session = today.isoformat()
    reset = p["entry"] == "close_reset"
    key = window if reset else session
    bought = 0
    while True:
        if p["entry"] == "once" and db.bought_in_session(conn, p["arm"], symbol, session):
            return bought
        lots = _all_lots(conn, p["arm"], symbol)
        anchor = chain_anchor(lots) if p["entry"] == "chain" else None
        if reset and key is None:
            n = 1
        elif reset:
            n = db.bought_in_window(conn, p["arm"], symbol, key) + 1
        else:
            n = db.bought_in_session(conn, p["arm"], symbol, session) + 1
        level = rules.buy_level(
            p["entry"], ref_close=ref, last_buy=anchor, drop=float(p["drop"]), bought_today=n - 1
        )
        if level is None:
            _refuse(conn, p, symbol, today, "no_reference_close")
            return bought
        if q["ask"] > level:
            return bought
        held = sum(1 for lot in lots if lot["status"] == "open")
        if held >= int(p["max_open_lots"]):
            _refuse(conn, p, symbol, today, "name_cap_full", {"level": level, "held": held})
            return bought
        if db.open_count(conn, p["arm"]) >= int(p["max_open_lots_total"]):
            _refuse(conn, p, symbol, today, "arm_cap_full", {"level": level})
            return bought
        if "follows" in p:
            full = _group_full(conn, p, symbol)
            if full is not None:
                _refuse(conn, p, symbol, today, "group_cap_full", {"level": level, **full})
                return bought
        shares = rules.lot_shares(float(p["lot_dollars"]), level)
        if shares < int(p["min_shares"]):
            _refuse(conn, p, symbol, today, "lot_too_small", {"level": level, "shares": shares})
            return bought
        if "follows" in p:
            held_cost = sum(int(x["quantity"]) * float(x["buy_price"]) for x in db.open_lots(conn, p["arm"]))
            if held_cost + shares * level > float(p["max_open_dollars"]) + 1e-9:
                _refuse(
                    conn,
                    p,
                    symbol,
                    today,
                    "dollar_ceiling",
                    {"level": level, "shares": shares, "open_cost": round(held_cost, 2)},
                )
                return bought
        pid = f"{p['arm']}:{symbol}:{key}:{n}"
        now = stamp
        fill = rules.buy_fill(level, q["ask"], q.get("prev_ask"))
        tgt = rules.target(p["target"], cost=fill, shares=shares, age=0, gain=float(p["gain"]))
        db.open_lot(
            conn,
            {
                "position_id": pid,
                "arm": p["arm"],
                "symbol": symbol,
                "entry_rule": p["entry"],
                "target_rule": p["target"],
                "quantity": shares,
                "ref_close": ref,
                "chained_from": anchor,
                "buy_level": level,
                "buy_price": fill,
                "buy_session": session,
                "buy_time": now,
                "buy_bid": q["bid"],
                "buy_ask": q["ask"],
                "status": "open",
                "target_price": tgt,
                "target_stage": "gain",
                "low_bid": q["bid"],
                "low_bid_time": now,
                "last_bid": q["bid"],
                "last_mark_time": now,
                "entry_value": round(-shares * fill, 2),
            },
        )
        db.record_decision(
            conn,
            trade_date=session,
            arm=p["arm"],
            symbol=symbol,
            mode="entry",
            reason="bought",
            accepted=True,
            detail=json.dumps(
                {"lot": pid, "level": level, "fill": fill, "shares": shares, "ref": ref, "anchor": anchor}
            ),
        )
        if anchor is not None:
            base = f"last lot {anchor:.2f}"
        elif p["entry"] in rules.STEP_RULES and n > 1:
            base = f"{'close' if reset else 'prev close'} {ref:.2f}, step {n}"
        elif reset:
            base = f"close {ref:.2f} ({key})"
        else:
            base = f"prev close {ref:.2f}"
        _log(
            f"{p['arm']} {symbol}: bought {shares} at {fill:.2f} (level {level:.2f}, {base}), "
            f"target {tgt:.2f}"
        )
        bought += 1


# --------------------------------------------------------------------------- the tick
def run_once(
    config: dict, conn, *, cache_path: str, when: datetime | None = None, force: bool = False
) -> dict:
    _home.beat("ladder")  # liveness is "the loop is turning over", never "it did work"
    when = when or now_et()
    today = when.date()
    base = defaults(config)
    if not force and not _cal.is_trading_day(today):
        return {"ok": True, "skipped": "not_a_trading_day"}
    if not force and not in_hours(when, base):
        return {"ok": True, "skipped": "outside_hours", "now_min": minute_of_day(when)}

    funds = stream_request.names(config)
    # A fund switched off or taken out takes no new lot, and what is held of it is marked and sold.
    known = stream_request.listed(config)
    selling = {s: known.get(s, {}) for s in stream_request.held_symbols(conn) if s not in funds}
    armset = arms(config)
    _note_followers(conn, config, armset, today.isoformat())
    _note_levels(conn, armset, today.isoformat())
    _note_symbols(conn, config, armset, today.isoformat())
    # One instant for the whole tick, the tick's own: its snapshot and every lot it buys or sells carry
    # it, so the chain anchor's event order is the order ticks happened in and a lot names its tick.
    stamp = when.astimezone(ET).isoformat(timespec="seconds")
    out: dict[str, dict] = {}
    marks = actions = 0
    for symbol, spec in {**funds, **selling}.items():
        q = provider.quote(cache_path, symbol, max_quote_age_seconds=float(base["max_quote_age_seconds"]))
        ref = provider.reference_close(cache_path, symbol, today)
        if q is not None:
            q = {**q, **_previous_quote(conn, symbol, today)}
        reset_ref, window = (
            close_window(conn, cache_path, symbol, when)
            if any(p["entry"] == "close_reset" for p in armset.values())
            else (None, None)
        )
        db.record_snapshot(
            conn,
            ts=stamp,
            trade_date=today.isoformat(),
            symbol=symbol,
            kind="tick",
            status="ok" if q else "no_fresh_quote",
            bid=q["bid"] if q else None,
            ask=q["ask"] if q else None,
            ref_close=ref,
            day_close=provider.day_close(cache_path, symbol, today),
            day_close_type=provider.day_close_type(cache_path, symbol, today),
        )
        for arm, params in armset.items():
            # A follower reads every fund on; a rule arm its own, and any other only to sell what it holds.
            reads = symbol in funds and ("follows" in params or buys_fund(params, symbol))
            if not reads and not db.open_lots(conn, arm, symbol):
                continue
            p = name_params(params, spec, symbol)
            if q is None:
                if reads:
                    _refuse(conn, p, symbol, today, "no_fresh_quote")
                out[f"{arm}:{symbol}"] = {"skipped": "no_fresh_quote"}
                continue
            marks += db.open_count(conn, arm)
            sold = run_sells(conn, p, symbol, q, today=today, stamp=stamp)
            if not reads or not buys_here(p, symbol, when):
                # An arm buys only its own funds, a follower only live's and inside live's window.
                bought = 0
            elif not force and _cal.is_early_close(today):
                # Half days (an NYSE early close) are not tradeable, by rule: no new lot, all day,
                # extended hours included. What the arm already holds is still marked and sold.
                _refuse(conn, p, symbol, today, HALF_DAY_REASON)
                bought = 0
            elif p["entry"] == "close_reset":
                bought = run_buys(conn, p, symbol, q, reset_ref, today=today, stamp=stamp, window=window)
            else:
                bought = run_buys(conn, p, symbol, q, ref, today=today, stamp=stamp)
            actions += sold + bought
            out[f"{arm}:{symbol}"] = {"sold": sold, "bought": bought}
    db.record_iteration(
        conn,
        ran_at=time.time(),
        session_date=today.isoformat(),
        phase="session",
        status="ok",
        open_positions=db.open_count(conn),
        marks_written=marks,
        actions_taken=actions,
        note=json.dumps(out) if actions else None,
    )
    return {"ok": True, "phase": "session", "actions": actions, "by_arm": out}


def _note_followers(conn, config: dict, armset: dict[str, dict], day: str) -> None:
    """Journal a follower, or a `close_reset` arm, joining: one `arms` row dated the first session it
    ticks, the roster before it and with it (pmcc's `_note_arm_starts`). `arms` does not cut the other
    arms' era. No second row while the latest `arms` row already lists it. Best-effort, as pmcc's is."""
    try:
        followers = [a for a, p in armset.items() if "follows" in p or p["entry"] == "close_reset"]
        if not followers:
            return
        rows = [r for r in db.measurement_breaks(conn) if r["key"] == "arms"]
        listed = set((rows[-1]["new_value"] or "").split(", ")) if rows else set()
        for arm in followers:
            if arm in listed:
                continue
            before = [a for a in armset if a != arm and (a not in followers or a in listed)]
            p = armset[arm]
            if "follows" in p:
                note = (
                    f"{arm} joins from {day}, following live.arm {p['follows']} on {', '.join(p['funds'])} "
                    "with the live limits; the arms already running keep their rules"
                )
            else:
                note = (
                    f"{arm} joins from {day} on the close_reset rule: session's steps from the latest "
                    "regular close, latched at the close; the arms already running keep their rules"
                )
            db.record_measurement_break(
                conn,
                break_date=day,
                key="arms",
                old_value=", ".join(before),
                new_value=", ".join([*before, arm]),
                note=note,
            )
            listed.add(arm)
        _note_own_sizes(conn, armset, rows, day)
    except Exception as exc:  # noqa: BLE001 -- never let telemetry break the loop
        _log(f"follower journaling failed (non-fatal): {type(exc).__name__}: {exc}")


OWN_SIZES = "takes each symbol's own live ladder settings"


def _note_own_sizes(conn, armset: dict[str, dict], rows: list[dict], day: str) -> None:
    """Journal, once, the first session a follower trades a symbol by its own live ladder settings. The roster
    is the same either side. On the day the follower joins it waits: one `arms` row a day."""
    if not rows or any(OWN_SIZES in (r["note"] or "") or r["break_date"] == day for r in rows):
        return
    roster = rows[-1]["new_value"] or ""
    for arm, p in armset.items():
        own = p.get("ladders") if "follows" in p and arm in roster.split(", ") else None
        if own:
            said = "; ".join(f"{s} {', '.join(f'{k} {v}' for k, v in x.items())}" for s, x in own.items())
            db.record_measurement_break(
                conn,
                break_date=day,
                key="arms",
                old_value=roster,
                new_value=roster,
                note=f"{arm} {OWN_SIZES} from {day}: {said}",
            )
            return


def levels_words(levels: dict[str, dict[str, float]]) -> str:
    """An arm's own levels for its funds, as its break row says them: `TQQQ: 4% under, 2% over cost`."""
    return "; ".join(
        f"{f}: {round(x['drop'] * 100, 4):g}% under, {round(x['gain'] * 100, 4):g}% over cost"
        for f, x in sorted(levels.items())
    )


def _note_levels(conn, armset: dict[str, dict], day: str) -> None:
    """Journal an edit to an arm's `levels`: one `levels:<arm>` row, dated the first session that ticks by
    it, with the levels before and after. It re-prices the lots the arm holds on the fund, so it starts that
    arm's count again and no other's (`changes.touches`). One row a date: a second edit the same day is
    journaled by the next session. Best-effort, as `_note_followers` is."""
    try:
        said = {r["key"]: r["new_value"] or "" for r in db.measurement_breaks(conn)}  # oldest first
        for arm, p in armset.items():
            if "follows" in p:
                continue
            key, now = f"levels:{arm}", levels_words(p.get("levels", {}))
            if now == said.get(key, ""):
                continue
            db.record_measurement_break(
                conn,
                break_date=day,
                key=key,
                old_value=said.get(key, ""),
                new_value=now,
                note=f"{arm}'s own levels for its funds change from {day}; lots it holds on a fund it trades "
                "are re-priced",
            )
    except Exception as exc:  # noqa: BLE001 -- never let telemetry break the loop
        _log(f"levels journaling failed (non-fatal): {type(exc).__name__}: {exc}")


def _funds_until(conn, arm: str, day: str) -> list[str]:
    """Every fund the loop ticked in the last session before `day`, for an arm with no `symbols` row yet: none
    for an arm with no record then."""
    ran = conn.execute(
        "SELECT 1 FROM ladder_decisions WHERE arm = ? AND trade_date < ? "
        "UNION SELECT 1 FROM ladder_positions WHERE arm = ? AND buy_session < ?",
        (arm, day, arm, day),
    ).fetchone()
    if ran is None:
        return []
    return [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT symbol FROM ladder_snapshots WHERE kind = 'tick' AND trade_date = "
            "(SELECT MAX(trade_date) FROM ladder_snapshots WHERE kind = 'tick' AND trade_date < ?)",
            (day,),
        )
    ]


def _note_symbols(conn, config: dict, armset: dict[str, dict], day: str) -> None:
    """Journal an edit to the funds an arm buys: one `symbols:<arm>` row, dated the first session that ticks
    by it, with its funds before and after. Written from the first time an arm lists its funds. That row has
    the same funds on both sides where the list is what it bought already, and starts no count again
    (`changes.touches`): it is what the next edit is read against. One row a date, as `_note_levels`."""
    try:
        said = {r["key"]: r["new_value"] or "" for r in db.measurement_breaks(conn)}  # oldest first
        on = stream_request.names(config)
        for arm, p in armset.items():
            key = f"symbols:{arm}"
            if "follows" in p or ("symbols" not in p and key not in said):
                continue
            mine = p.get("symbols", on)
            now = ", ".join(sorted(mine))
            was = said.get(key)
            if was is None:
                # Read on the funds switched on: one off, or taken out with a lot still held, was not bought.
                before = {f for f in _funds_until(conn, arm, day) if f in on}
                was = now if before and before == {f for f in mine if f in on} else ", ".join(sorted(before))
            elif was == now:
                continue
            db.record_measurement_break(
                conn,
                break_date=day,
                key=key,
                old_value=was,
                new_value=now,
                note=f"{arm} buys {now} from {day}; what it holds on any other fund is still sold",
            )
    except Exception as exc:  # noqa: BLE001 -- never let telemetry break the loop
        _log(f"symbols journaling failed (non-fatal): {type(exc).__name__}: {exc}")


def run_status(config: dict, conn, *, cache_path: str) -> dict:
    """The watchdog's health object: files only, no broker, no network."""
    when = now_et()
    today = when.date()
    base = defaults(config)
    funds = {}
    for symbol, spec in stream_request.names(config).items():
        q = provider.quote(cache_path, symbol, max_quote_age_seconds=float(base["max_quote_age_seconds"]))
        ref = provider.reference_close(cache_path, symbol, today)
        levels = {}
        for arm, params in arms(config).items():
            if not buys_fund(params, symbol):
                continue
            params = name_params(params, spec, symbol)
            lots = _all_lots(conn, arm, symbol)
            anchor = chain_anchor(lots) if params["entry"] == "chain" else None
            if params["entry"] == "close_reset":
                arm_ref, window = close_window(conn, cache_path, symbol, when, latch=False)
                count = db.bought_in_window(conn, arm, symbol, window) if window else 0
            else:
                arm_ref, count = ref, db.bought_in_session(conn, arm, symbol, today.isoformat())
            levels[arm] = rules.buy_level(
                params["entry"],
                ref_close=arm_ref,
                last_buy=anchor,
                drop=float(params["drop"]),
                bought_today=count,
            )
        funds[symbol] = {
            "bid": q["bid"] if q else None,
            "ask": q["ask"] if q else None,
            "ref_close": ref,
            "next_buy": levels,
        }
    return {
        "ok": True,
        "date": today.isoformat(),
        "hours": f"{base['session_start']}-{base['session_end']} ET",
        "in_hours": _cal.is_trading_day(today) and in_hours(when, base),
        "arms": {a: {"entry": p["entry"], "target": p["target"]} for a, p in arms(config).items()},
        "funds": funds,
        "open_lots": [
            {
                k: lot[k]
                for k in (
                    "position_id",
                    "quantity",
                    "buy_price",
                    "buy_session",
                    "target_price",
                    "target_stage",
                    "last_bid",
                )
            }
            for lot in db.open_lots(conn)
        ],
        "stream_cache": cache_path,
        "stream_cache_present": os.path.exists(cache_path),
    }


# --------------------------------------------------------------------------- backfill
def _refusal(reason: str, why: str) -> dict:
    return {"ok": False, "refused": reason, "why": why}


def _backfill_check(conn, config: dict, *, arm: str, day: str, replace: bool) -> dict | tuple[dict, list]:
    """The refusals, before anything is written: the arm's params and the session's ticks, or a refusal."""
    declared = _declared(config)
    if arm not in declared:
        return _refusal("unknown_arm", f"{arm!r} is not an enabled arm")
    if not is_follower(declared[arm]):
        return _refusal("not_a_follower", f"{arm!r} is a rule arm: it ticked its sessions itself")
    try:
        params = follower_params(config, arm, declared[arm])
    except ValueError as exc:
        return _refusal("unresolved_arm", str(exc))
    if not _cal.is_trading_day(date.fromisoformat(day)):
        return _refusal("not_a_trading_day", f"{day} is not a trading day")
    ticks = [
        dict(r)
        for r in conn.execute(
            "SELECT id, ts, symbol, status, bid, ask, ref_close FROM ladder_snapshots "
            "WHERE trade_date = ? AND kind = 'tick' ORDER BY id",
            (day,),
        )
    ]
    if not ticks:
        return _refusal("no_recorded_ticks", f"paper recorded no tick on {day}")
    later = conn.execute(
        "SELECT MAX(trade_date) FROM ladder_snapshots WHERE kind = 'tick' AND trade_date > ?", (day,)
    ).fetchone()[0]
    if later:
        return _refusal(
            "not_the_latest_session", f"paper has ticked {later} since: only the latest session replays"
        )
    joined = [
        r
        for r in db.measurement_breaks(conn)
        if r["key"] == "arms" and r["break_date"] <= day and arm in (r["new_value"] or "").split(", ")
    ]
    if not joined:
        return _refusal("not_joined", f"no `arms` break has {arm} joining on or before {day}")
    held = conn.execute(
        "SELECT COUNT(*) FROM ladder_positions WHERE arm = ? AND buy_session = ?", (arm, day)
    ).fetchone()[0]
    said = conn.execute(
        "SELECT COUNT(*) FROM ladder_decisions WHERE arm = ? AND trade_date = ?", (arm, day)
    ).fetchone()[0]
    if (held or said) and not replace:
        return _refusal("has_rows", f"{arm} has {held} lots and {said} decisions on {day}: pass --replace")
    sold = conn.execute(
        "SELECT COUNT(*) FROM ladder_positions WHERE arm = ? AND buy_session < ? AND sell_session = ?",
        (arm, day, day),
    ).fetchone()[0]
    if sold:
        return _refusal(
            "sold_from_an_earlier_session",
            f"{arm} sold {sold} lot(s) bought before {day} that day; a replay cannot redo it",
        )
    return params, ticks


def _replay(conn, config: dict, params: dict, ticks: list[dict], *, day: str) -> dict:
    """Run the arm through the ticks as `run_once` would, writing only its lots and decisions, each
    stamped with its tick's own time. No snapshot, iteration, heartbeat or cache read."""
    session = date.fromisoformat(day)
    base = defaults(config)
    names = stream_request.names(config)
    half = _cal.is_early_close(session)
    prev: dict[str, dict] = {}
    bought = sold = replayed = 0
    try:
        for t in ticks:
            when = datetime.fromisoformat(t["ts"])
            if not in_hours(when, base):
                continue
            replayed += 1
            db._store.now = lambda ts=t["ts"]: ts  # noqa: SLF001 -- every row the replay writes carries its tick's time
            symbol = str(t["symbol"]).upper()
            p = name_params(params, names.get(symbol, {}), symbol)
            if t["status"] != "ok" or t["bid"] is None or t["ask"] is None:
                _refuse(conn, p, symbol, session, "no_fresh_quote")
                continue
            q = {"bid": t["bid"], "ask": t["ask"], **prev.get(symbol, {"prev_bid": None, "prev_ask": None})}
            prev[symbol] = {"prev_bid": t["bid"], "prev_ask": t["ask"]}
            sold += run_sells(conn, p, symbol, q, today=session, stamp=t["ts"])
            if not buys_here(p, symbol, when):
                continue
            if half:
                _refuse(conn, p, symbol, session, HALF_DAY_REASON)
                continue
            bought += run_buys(conn, p, symbol, q, t["ref_close"], today=session, stamp=t["ts"])
    finally:
        db._store.__dict__.pop("now", None)  # noqa: SLF001 -- back to the store's own clock
    lots = [r[0] for r in conn.execute(
        "SELECT position_id FROM ladder_positions WHERE arm = ? AND buy_session = ? ORDER BY position_id",
        (params["arm"], day),
    )]  # fmt: skip
    return {"ticks": replayed, "bought": bought, "sold": sold, "lots": lots}


def _delete_session(conn, arm: str, day: str) -> dict:
    lots = conn.execute("DELETE FROM ladder_positions WHERE arm = ? AND buy_session = ?", (arm, day)).rowcount
    said = conn.execute("DELETE FROM ladder_decisions WHERE arm = ? AND trade_date = ?", (arm, day)).rowcount
    conn.commit()
    return {"lots": lots, "decisions": said}


def replay_session(
    config: dict, db_path: str, *, arm: str, day: str, replace: bool = False, dry_run: bool = False
) -> dict:
    """Backfill one session for a follower that joined late: replay it through paper's recorded ticks
    of that session, as if it had ticked them. Only the latest session, only a follower that has joined
    (its `arms` break), and only its own rows: with `replace`, its lots bought that session and its
    decisions that session are deleted first. Holds the paper loop's lock, after a backup of the ledger
    beside it (`.bak-backfill-<stamp>`). `dry_run` replays on an in-memory copy and writes nothing.
    Returns the counts and the lots, or a refusal ({ok: false, refused, why})."""
    import sqlite3

    source = db.connect(db_path)
    try:
        checked = _backfill_check(source, config, arm=arm, day=day, replace=replace)
        if isinstance(checked, dict):
            return checked
        params, ticks = checked
        if dry_run:
            mem = sqlite3.connect(":memory:")
            mem.row_factory = source.row_factory
            source.backup(mem)
            deleted = _delete_session(mem, arm, day)
            out = _replay(mem, config, params, ticks, day=day)
            mem.close()
            return {
                "ok": True,
                "dry_run": True,
                "arm": arm,
                "date": day,
                "backup": None,
                "deleted": deleted,
                **out,
            }
        lock = os.path.join(os.path.dirname(os.path.abspath(db_path)), "paper_loop.lock")
        if not looplock.acquire(lock, 180, alive=looplock.pid_alive):
            return _refusal(
                "loop_running", "the paper loop holds its lock: try again after its tick, or after hours"
            )
        try:
            backup = f"{db_path}.bak-backfill-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            with sqlite3.connect(backup) as out_conn:
                source.backup(out_conn)
            out_conn.close()
            deleted = _delete_session(source, arm, day) if replace else {"lots": 0, "decisions": 0}
            out = _replay(source, config, params, ticks, day=day)
            db.record_decision(
                source,
                trade_date=day,
                arm=arm,
                symbol="-",
                mode="backfill",
                reason="replayed",
                accepted=True,
                detail=json.dumps(
                    {"backup": backup, "deleted": deleted, **{k: out[k] for k in ("ticks", "bought", "sold")}}
                ),
            )
            _log(
                f"{arm}: backfilled {day} from {out['ticks']} ticks: bought {out['bought']}, "
                f"sold {out['sold']}; backup {backup}"
            )
        finally:
            looplock.release(lock)
        return {
            "ok": True,
            "dry_run": False,
            "arm": arm,
            "date": day,
            "backup": backup,
            "deleted": deleted,
            **out,
            "recovery": "writes commit one by one: restore the backup file if this was wrong",
        }
    finally:
        source.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="cherrypick-ladder paper session driver")
    ap.add_argument("--config")
    ap.add_argument("--db")
    ap.add_argument("--stream-cache")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--interval", type=int, metavar="SECONDS")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--force", action="store_true", help="act outside the hours (testing only)")
    args = ap.parse_args(argv)

    config = climod.load_config(args.config)
    cache_path = args.stream_cache or provider.stream_cache_path(config)
    db_path = db.resolve_path(args.db)
    conn = db.connect(db_path)
    stream_request.register(config, conn, db_path)

    if args.status:
        print(json.dumps(run_status(config, conn, cache_path=cache_path), indent=2, default=str))
        return 0
    if not (args.once or args.interval):
        ap.error("choose one of --once, --interval, --status")
    if not looplock.acquire(_loop_lock_path(), 180, alive=looplock.pid_alive):
        print(json.dumps({"ok": True, "skipped": "another paper loop is already running"}))
        return 0
    try:
        if args.once:
            print(
                json.dumps(
                    run_once(config, conn, cache_path=cache_path, force=args.force), indent=2, default=str
                )
            )
            return 0
        _log(f"loop starting, interval {args.interval}s, cache {cache_path}")
        while True:
            now = now_et()
            if not args.force and not in_hours(now, defaults(config)):
                break
            try:
                run_once(config, conn, cache_path=cache_path, force=args.force)
                stream_request.register(config, conn, db_path)
            except Exception as exc:  # noqa: BLE001
                _log(f"iteration error (continuing): {type(exc).__name__}: {exc}")
            time.sleep(args.interval)
        _log("session closed")
        return 0
    finally:
        looplock.release(_loop_lock_path())


__all__ = ["ET", "run_once", "run_status", "chain_anchor", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
