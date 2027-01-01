"""What the console's help tab says of the rule: the settings as the loops read them now, and one made-up week
worked by the rule itself. `cli guide`.

Config only: no ledger, cache or broker is opened, so it answers on a machine that has never run. Paper's part
and live's are read apart, and one that does not read is None with why, never a default in its place. A
setting the arms do not share is None too, and the page says each has its own.
"""

from __future__ import annotations

from cherrypick.ladder import analytics, day, live_gates, paper_loop, rules, stream_request

#: The made-up fund: each day's price as (part of the day gone, price), the day's last point its close. The
#: first day's steps start from `CLOSE_BEFORE`. Drawn so one lot sells and two are left open by the end.
CLOSE_BEFORE = 50.00
WEEK = (
    ("Mon", ((0.0, 50.00), (0.1, 48.50), (0.45, 46.00), (0.95, 46.80))),
    ("Tue", ((0.0, 46.80), (0.3, 45.00), (0.7, 48.40), (0.95, 46.00))),
    ("Wed", ((0.0, 46.00), (0.55, 42.00), (0.95, 42.40))),
    ("Thu", ((0.0, 42.40), (0.45, 39.00), (0.95, 39.20))),
    ("Fri", ((0.0, 39.20), (0.45, 37.40), (0.85, 38.00))),
)
_STEPS_SHOWN = 2


def _lot(name: str, shares: int, buy: float, at: float) -> dict:
    return {"name": name, "shares": shares, "buy": buy, "bought_at": at, "sell": None, "sold_at": None}


def _money(lot: dict, bid: float) -> dict:
    """The lot's own money: its sale where it sold, else what selling at `bid` would make."""
    m = rules.money(lot["shares"], lot["buy"], bid if lot["sell"] is None else lot["sell"])
    return {
        k: m[k]
        for k in ("entry_value", "exit_value", "gross_pnl", "fees", "settlement", "slippage", "net_pnl")
    }


def example() -> dict:
    """The made-up week under the every-session rule and a fixed target, at the rule's own drop and gain and
    the default lot size, never this machine's settings: an illustration must not change its story."""
    size = float(paper_loop.DEFAULTS["lot_dollars"])
    lots: list[dict] = []
    days, path, close = [], [], CLOSE_BEFORE
    for n, (name, points) in enumerate(WEEK):

        def level(k: int, ref: float = close) -> float:
            return rules.buy_level("session", ref_close=ref, last_buy=None, bought_today=k)

        bought = 0
        days.append({"day": name, "steps": [level(k) for k in range(_STEPS_SHOWN)]})
        path += [[round(n + x, 4), price] for x, price in points]
        for (x0, p0), (x1, p1) in zip(points, points[1:], strict=False):

            def when(price: float, a=(x0, p0), b=(x1, p1), n=n) -> float:
                return round(n + a[0] + (b[0] - a[0]) * (price - a[1]) / (b[1] - a[1]), 4)

            while p1 <= level(bought) < p0:
                price = level(bought)
                lots.append(_lot(chr(65 + len(lots)), rules.lot_shares(size, price), price, when(price)))
                bought += 1
            for lot in lots:
                sale = rules.target("fixed", cost=lot["buy"], shares=lot["shares"], age=0)
                if lot["sell"] is None and p0 < sale <= p1:
                    lot.update(sell=sale, sold_at=when(sale))
        close = points[-1][1]
    out = [{**lot, **_money(lot, close)} for lot in lots]
    sold = [x for x in out if x["sell"] is not None]
    held = [x for x in out if x["sell"] is None]
    sold_net = round(sum(x["net_pnl"] for x in sold), 2)
    fees = round(sum(x["fees"] for x in held), 2)
    return {
        "drop": rules.DROP,
        "gain": rules.GAIN,
        "lot_dollars": size,
        "days": days,
        "path": path,
        "bid": close,
        "lots": out,
        "sold_net": sold_net,
        "open_fees": fees,
        "total": round(sold_net + sum(x["gross_pnl"] for x in held) - fees, 2),
    }


def _shared(values) -> float | int | str | None:
    """The one value they all hold, or None where they differ or there are none."""
    held = set(values)
    return held.pop() if len(held) == 1 else None


def _paper(config: dict) -> dict:
    """Paper's arms as they run, by buy rule, and what the ones with a rule of their own share."""
    arms = paper_loop.arms(config)
    own = [p for p in arms.values() if "follows" not in p]
    names = stream_request.names(config)
    base = paper_loop.defaults(config)
    on = {
        f: [paper_loop.name_params(p, spec, f) for p in own if paper_loop.buys_fund(p, f)]
        for f, spec in names.items()
    }

    def levels(key: str, ps: list[dict]) -> float | None:
        """The one drop or gain `ps` trade every fund by, or None where an arm or a fund has its own."""
        every = (x for p in ps for x in (p, *(v for f, v in p.get("levels", {}).items() if f in names)))
        return _shared(float(x[key]) for x in every)

    return {
        "arms": [
            {
                "arm": a,
                "entry": p["entry"],
                "target": p["target"],
                "follows": "follows" in p,
                # The funds it buys where it lists its own; None where it buys every one.
                "symbols": p.get("symbols"),
                # Each fund it buys and sells by a drop and gain of its own.
                "levels": p.get("levels", {}),
            }
            for a, p in arms.items()
        ],
        "buys": [
            {"entry": e, "drop": levels("drop", [p for p in arms.values() if p["entry"] == e])}
            for e in rules.ENTRY_RULES
            if any(p["entry"] == e for p in arms.values())
        ],
        "drop": levels("drop", own),
        "gain": levels("gain", own),
        "funds": [
            {
                "symbol": f,
                "lot_dollars": _shared(float(p["lot_dollars"]) for p in ps),
                "max_open_lots": _shared(int(p["max_open_lots"]) for p in ps),
                "drop": _shared(float(p["drop"]) for p in ps),
                "gain": _shared(float(p["gain"]) for p in ps),
            }
            for f, ps in on.items()
        ],
        "max_open_lots_total": _shared(int(p["max_open_lots_total"]) for p in own),
        "hours": {"start": str(base["session_start"]), "end": str(base["session_end"])},
    }


def _live(config: dict) -> dict:
    """What live trades by and the limits that stop its buys; raises ValueError where they do not add up."""
    p = paper_loop.follower_params(config, "live", {})
    block = live_gates.live_block(config)
    frac, ceiling = float(block["drawdown_breaker_frac"]), float(p["max_open_dollars"])
    return {
        "arm": p["follows"],
        "funds": p["funds"],
        "lot_dollars": p["lot_dollars"],
        "min_shares": int(p["min_shares"]),
        "sizes": {f: float(day.live_on(p, f)["lot_dollars"]) for f in p["funds"]},
        "off": [f for f in p["funds"] if not live_gates.ladder(p, f)["enabled"]],
        "lots": day.live_limits(p)["lots"],
        "max_open_dollars": ceiling,
        "loss_dollars": -rules.breaker_state([], {}, ceiling, frac)["limit"],
        "loss_frac": frac,
        "hours": {"start": p["buy_start"], "end": p["buy_end"]},
        "dry_run": block.get("dry_run") is not False,
        "halt_cancels": live_gates.halt_resting_entries(config)[0] == "cancel",
    }


def _part(read, config: dict | None, unread: str | None) -> tuple[dict | None, str | None]:
    if config is None:
        return None, unread
    try:
        return read(config), None
    except Exception as exc:  # noqa: BLE001 - any shape of settings: this part says why, the rest still reads
        return None, str(exc) or type(exc).__name__


def guide(config: dict | None, unread: str | None = None) -> dict:
    """`config` None where the settings file could not be read, with `unread` saying so."""
    paper, paper_problem = _part(_paper, config, unread)
    live, live_problem = _part(_live, config, unread)
    return {
        "ok": True,
        "paper": paper,
        "paper_problem": paper_problem,
        "live": live,
        "live_problem": live_problem,
        "rule": {
            "hold_days": rules.DECAY_HOLD_DAYS,
            "breakeven_days": rules.DECAY_BREAKEVEN_DAYS,
            "floor": rules.DECAY_FLOOR,
            "old_days": analytics.HOSPITAL_DAYS,
            "fresh_minutes": round(analytics.OVERNIGHT_MAX_QUOTE_AGE_SECONDS / 60),
        },
        "example": example(),
    }


__all__ = ["example", "guide"]
