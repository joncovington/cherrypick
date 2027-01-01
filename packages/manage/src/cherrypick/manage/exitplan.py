"""The exit plan of a trade that has not been opened yet: where it takes its gain, where it cuts its loss,
and the day it comes off.

There is no second calculation here. A screener's pick is put through `evaluate.evaluate_trade` as if it
had been opened that session at the list's price, and the plan is read off the levels that come back, so
the plan shown at entry and the levels the daily review judges the opened trade by are the same ones.

A price is what one share's worth of the position costs or brings; the dollars beside it are one
contract's P&L at that price, after the opening fee and the fee to close. Each line names the rule that
sets it and that rule's evidence grade. None of these exits has a tested edge: they limit losses.

Advice only. This module reads nothing, writes nothing and knows no broker.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from cherrypick.core import fees

from cherrypick.manage import evaluate as _evaluate
from cherrypick.manage import rules as _rules

MULTIPLIER = 100
# The income lists that carry a trade, in the file's own spelling.
LISTS = ("short-puts", "covered-calls", "credit-spreads", "debit-spreads", "jade-lizards")


def key(name: str, options: list[str]) -> str:
    """A row's place in the plans file: its list and its options as the list spells and orders them."""
    return "|".join([name, *options])


def _mid(quote: dict[str, Any]) -> float | None:
    bid, ask = quote.get("bid"), quote.get("ask")
    return None if bid is None or ask is None else (float(bid) + float(ask)) / 2


def _leg(option: str, right: str, strike: float, expiry: str, quantity: int, mid: float | None) -> dict:
    return {
        "option": option,
        "right": right,
        "strike": float(strike),
        "expiration": expiry,
        "quantity": quantity,
        "mid": mid,
    }


def _raw(symbol: str, leg: dict[str, Any]) -> dict[str, Any]:
    """The leg as a broker snapshot spells it, opened at its own mid."""
    return {
        "symbol": leg["option"],
        "underlying": symbol,
        "instrument_type": "Equity Option",
        "quantity": leg["quantity"],
        "expiration": leg["expiration"],
        "right": leg["right"],
        "strike": leg["strike"],
        "open_price": leg["mid"],
        "mid": leg["mid"],
        "priced": True,
        "value": leg["quantity"] * leg["mid"] * MULTIPLIER,
        "open_pl": 0.0,
    }


def _opened(session: date, legs: list[dict[str, Any]], cash: float, fee: float) -> dict[str, Any]:
    """The order chain of a trade opened that session: one order, every leg in it."""
    order = {
        "executed_at": f"{session.isoformat()}T15:00:00Z",
        "role": "open",
        "net": cash,
        "fees": -fee,
        "unit": 1,
        "legs": [
            {
                "symbol": leg["option"],
                "action": "Sell to Open" if leg["quantity"] < 0 else "Buy to Open",
                "quantity": abs(leg["quantity"]),
                "price": leg["mid"],
            }
            for leg in legs
        ],
    }
    return {"cash": cash, "fees": -fee, "orders": [order]}


def _time_exit(trade: dict[str, Any], session: date, rules: dict[str, Any]) -> dict[str, Any] | None:
    """The day, the rule that sets it, and the plain date it counts to (`falls_on`) when the market's
    calendar moved it."""
    level = trade["exit_levels"].get("time_exit")
    if not level:
        return None
    kind = trade["kind"] if trade["kind"] in ("credit", "debit") else "directional"
    rule = level.get("rule") or f"{kind}.time_exit"
    day = date.fromisoformat(level["date"])
    front = date.fromisoformat(trade["nearest_short_expiry"] or trade["nearest_expiry"])
    evidence, count, falls_on = None, None, day
    if rule == "days_held":
        block = rules["days_held"]
        evidence, count = block["evidence"], int(block["days"])
        falls_on = session + timedelta(days=count)
    elif rule == "expiry":
        block = rules["expiry"]
        evidence, count = block["evidence"], int(block["close_by_dte"])
        falls_on = front - timedelta(days=count)
    elif rule in _rules.RULE_IDS and rule.endswith(".time_exit"):
        block = rules[kind]["time_exit"]
        evidence = block["evidence"]
        count = int(block["short_leg_dte"] if kind == "debit" else block["dte"])
        falls_on = front - timedelta(days=count)
    return {
        "date": day.isoformat(),
        "days": (day - session).days,
        "rule": rule,
        "count": count,
        "falls_on": None if falls_on == day else falls_on.isoformat(),
        "evidence": evidence,
    }


def lines(trade: dict[str, Any], session: date, rules: dict[str, Any]) -> dict[str, Any]:
    """The take profit, stop and time exit of a trade `evaluate_trade` judged, opened that `session`: each
    with the value it closes at, the rule that sets it and that rule's evidence; None where none does."""
    levels = trade["exit_levels"]
    prefix = trade["kind"] if trade["kind"] in ("credit", "debit") else "directional"
    block = rules[prefix]

    def line(name: str, evidence: Any) -> dict[str, Any] | None:
        level = levels.get(name)
        if not level or level.get("close_value") is None:
            return None
        return {
            "close_value": float(level["close_value"]),
            "rule": f"{prefix}.{name}",
            "evidence": evidence,
        }

    if prefix == "directional":
        tp_evidence = block["take_profit"]["evidence"]
    else:
        field = "capture" if prefix == "credit" else "gain_fraction"
        tp_evidence = _rules.for_shape(block["take_profit"], trade["shape"], field)[1]
    gain, stop = line("take_profit", tp_evidence), line("stop", block["stop"]["evidence"])
    if gain:
        level = levels["take_profit"]
        cap = level.get("capped_by_max_gain")
        # The share of the credit, the debit or (`capped`, and a directional trade) the most it can make.
        gain["share"] = cap["share"] if cap else level.get("target")
        gain["capped"] = bool(cap)
    if stop:
        stop["basis"] = basis = levels["stop"].get("basis") or "debit"
        # How much of its basis the trade may lose: of the credit, the debit or the most it can lose.
        name = {"credit": "loss_multiple_of_credit", "debit": "loss_fraction"}.get(basis)
        name = name or ("fallback_max_loss_fraction" if prefix == "credit" else "share_of_max_loss")
        stop["share"] = float(block["stop"][name])
    return {"take_profit": gain, "stop": stop, "time_exit": _time_exit(trade, session, rules)}


def plan(
    symbol: str,
    legs: list[dict[str, Any]],
    *,
    session: date,
    price: float,
    spot: float | None,
    rules: dict[str, Any],
    earnings_date: str | None = None,
    covered: bool = False,
    fee_open: float | None = None,
) -> dict[str, Any] | None:
    """The exit plan for one contract of `legs` opened that `session` at `price` a share: a credit is +, a
    debit is -. `fee_open` is the opening fee the list already shows, so the two agree. None when a leg has
    no quote, so the trade cannot be judged."""
    if not legs or any(leg["mid"] is None for leg in legs):
        return None
    if len(legs) == 1:
        # One leg is worth what the list sells it for, so the trade starts level.
        legs = [{**legs[0], "mid": abs(price)}]
    sold, bought = (
        sum(abs(leg["quantity"]) for leg in legs if leg["quantity"] * sign > 0) for sign in (-1, 1)
    )
    if fee_open is None:
        fee_open = fees.ic_open_fee(symbol, 1, legs=sold + bought, sell_legs=sold)
    fee_close = fees.ic_close_fee(symbol, 1, legs=sold + bought, sell_legs=bought)
    cash = price * MULTIPLIER
    trade = _evaluate.evaluate_trade(
        symbol,
        [_raw(symbol, leg) for leg in legs],
        {"last": spot, "earnings_date": earnings_date},
        session,
        None,
        rules,
        _opened(session, legs, cash, fee_open),
        covered={"shares": float(MULTIPLIER * sold), "share_cost": None} if covered else None,
    )
    found = lines(trade, session, rules)

    def priced(name: str) -> dict[str, Any] | None:
        level = found[name]
        if level is None:
            return None
        value = level.pop("close_value")
        return {
            "price": round(abs(value) / MULTIPLIER, 4),
            "side": "buy" if value < 0 else "sell",
            "dollars": round(value + cash - fee_open - fee_close, 2),
            **level,
        }

    gain, stop, out = priced("take_profit"), priced("stop"), found["time_exit"]
    report = _evaluate._date(earnings_date)
    return {
        "kind": trade["kind"],
        "shape": trade["shape"],
        "price": round(abs(price), 4),
        # The most of net liq one trade of this shape may risk.
        "risk_cap": _rules.per_trade_risk_pct(rules["portfolio"]["candidates"], trade["shape"]),
        "fee_open": fee_open,
        "fee_close": fee_close,
        "take_profit": gain,
        "stop": stop,
        "time_exit": out,
        # A report due while the plan would still hold the trade. The plan does not change for it.
        "earnings": report.isoformat() if report and out and session <= report <= _day(out) else None,
    }


def _day(time_exit: dict[str, Any]) -> date:
    return date.fromisoformat(time_exit["date"])


def for_lists(doc: dict[str, Any], rules: dict[str, Any]) -> dict[str, dict[str, Any] | None]:
    """{key: plan} for every trade in a day's income lists: each width of a spread and each form of a jade
    lizard has its own."""
    session = date.fromisoformat(doc["session"])
    lists = doc.get("lists") or {}
    out: dict[str, dict[str, Any] | None] = {}

    def add(name: str, row: dict, legs: list[dict], price: float | None, terms: dict | None, **kw: Any):
        if price is None:
            return
        out[key(name, [leg["option"] for leg in legs])] = plan(
            row["symbol"],
            legs,
            session=session,
            price=price,
            spot=row.get("spot"),
            rules=rules,
            earnings_date=row.get("earnings_date"),
            fee_open=(terms or {}).get("fee_open"),
            **kw,
        )

    for name, right in (("short-puts", "P"), ("covered-calls", "C")):
        for row in lists.get(name) or []:
            legs = [_leg(row["option"], right, row["strike"], row["expiry"], -1, row.get("mid"))]
            add(name, row, legs, row.get("working"), row.get("trade"), covered=right == "C")

    for row in lists.get("credit-spreads") or []:
        right, short = "C" if row["spread"] == "call" else "P", row["short"]
        # The rule's pick can be a width of its own, and a selection can sell a strike of its own.
        chosen = [(short, w) for w in [*row["widths"], row.get("pick")]]
        chosen += [((s or {}).get("short"), s) for s in (row.get("selections") or {}).values()]
        for sells, w in chosen:
            if not sells or not w or not w.get("long_option"):  # a width the chain could not make
                continue
            # The list keeps the long's strike and the spread's mid, not the long's own quote.
            sold, mid = _mid(sells), w.get("credit_mid")
            legs = [
                _leg(sells["option"], right, sells["strike"], row["expiry"], -1, sold),
                _leg(
                    w["long_option"],
                    right,
                    w["long"],
                    row["expiry"],
                    1,
                    None if sold is None or mid is None else sold - mid,
                ),
            ]
            add("credit-spreads", row, legs, w.get("credit"), w.get("trade"))

    for row in lists.get("debit-spreads") or []:
        right, long = "C" if row["spread"] == "call" else "P", row["long"]
        for w in row["widths"]:
            short = w["short"]
            legs = [
                _leg(long["option"], right, long["strike"], row["expiry"], 1, _mid(long)),
                _leg(short["option"], right, short["strike"], row["expiry"], -1, _mid(short)),
            ]
            add("debit-spreads", row, legs, None if w.get("debit") is None else -w["debit"], w.get("trade"))

    for row in lists.get("jade-lizards") or []:
        for form in (row.get("classic"), row.get("defined")):
            if form:
                legs = [
                    _leg(x["option"], x["right"], x["strike"], row["expiry"], x["qty"], _mid(x))
                    for x in form["legs"]
                ]
                add("jade-lizards", row, legs, form.get("credit"), form.get("trade"))
    return out


def for_time_spread(row: dict[str, Any], session: date, rules: dict[str, Any]) -> dict[str, Any] | None:
    """The plan of one of the scanner's calendars or diagonals (`timespreads.describe`), at its mid."""
    (long, short), quotes = (row["long"], row["short"]), row["entry_quotes"]
    legs = [
        _leg(x["option"] or "", x["right"], x["strike"], row[when], quantity, (bid + ask) / 2)
        for x, when, quantity, (bid, ask) in ((long, "back", 1, quotes[0]), (short, "front", -1, quotes[1]))
    ]
    return plan(
        row["underlying"],
        legs,
        session=session,
        price=-row["debit_mid"],
        spot=row.get("spot"),
        rules=rules,
        earnings_date=row.get("earnings_date"),
    )


def planned(rows: list[dict[str, Any]], session: date, rules: dict[str, Any]) -> list[dict[str, Any]]:
    """The scanner's rows, each with its `exit_plan`, and its take profit, value stop and last day read
    from it, so no surface shows a figure the plan does not."""
    out = []
    for row in rows:
        p = for_time_spread(row, session, rules)
        new = {**row, "exit_plan": p}
        if p and p["take_profit"] and p["stop"] and p["time_exit"]:
            new["take_profit"] = round(p["take_profit"]["price"], 2)
            new["value_stop"] = round(p["stop"]["price"], 2)
            new["roll_by"] = p["time_exit"]["date"]
        out.append(new)
    return out
