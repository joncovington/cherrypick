"""MEIC's SPX and XSP 0DTE condors, priced along the recorded quote history (`core.quotehistory`,
~15 s from 2026-10-13): the one place a trade has a dense enough path to attribute by the step.

A condor is four legs on one expiry (the session's close); the cash-settled index options are European,
so `core.bs` prices them at zero carry. A side that exited early (a stop) stops being held at its exit
time; the part of the trade's P&L outside the marks (a fill against the mid, the last sample before an
exit, settlement) is `unmarked`, so the marked figure plus it equals the ledger's gross. The
quotes may end before the trade does: `first_mark`, `last_mark` and `coverage` (the marked stretch's
share of the time between entry and exit) say how much of the trade the marked path is.

The money, top to bottom: marked + unmarked = gross; gross - fees - settlement = net; slippage is
already inside gross; a settlement the ledger does not record is None, never 0.
"""

from __future__ import annotations

from datetime import date

from cherrypick.core import attribution as A
from cherrypick.core import excursions

SYMBOLS = ("SPX", "XSP")
SIDES = {"put": ("P", -1), "call": ("C", 1)}  # right, and the sign of the wing against the short strike


def _legs(row: dict, exits: dict, expiry: date) -> list[A.Leg]:
    size = float(row.get("quantity") or 1)
    mult = float(row.get("dollar_multiplier") or 100.0)
    width = float(row["wing_width"])
    legs = []
    for side, (right, wing) in SIDES.items():
        short = float(row[f"{side}_strike"])
        until = exits.get(side)
        legs.append(A.Leg(f"{side}_short", short, right, -size, mult, expiry, until=until))
        legs.append(A.Leg(f"{side}_long", short + wing * width, right, size, mult, expiry, until=until))
    return legs


def _marks(samples: list[dict], legs: list[A.Leg]) -> list[A.Mark]:
    marks = []
    for s in samples:
        mids = {}
        for leg in legs:
            q = s["puts" if leg.right == "P" else "calls"].get(leg.strike)
            mids[leg.id] = None if q is None else q.get("mid")
        marks.append(A.Mark(excursions.as_et(s["ts"]), s.get("underlying_price"), mids))
    return marks


def _coverage(samples: list[dict], t0, t1) -> float | None:
    """The share of the trade's time (entry to exit) the marked path spans, 0 to 1."""
    held = (t1 - t0).total_seconds()
    return round((samples[-1]["ts"] - samples[0]["ts"]) / held, 4) if held > 0 else None


def trade(conn, position_id: str, record: dict, load, *, clock: str = A.TRADING) -> dict | str:
    """One condor's attribution with its money laid out to add up, or the reason it cannot be read.
    `load(symbol, trade_date)` hands over a session's samples (`quotehistory.session`)."""
    row = conn.execute("SELECT * FROM ic_trades WHERE ic_order_id = ?", (position_id,)).fetchone()
    if row is None:
        return f"no position {position_id!r}"
    t = dict(row)
    gross = record.get("gross_pnl")
    if gross is None or record.get("fees") is None or record.get("net_pnl") is None:
        return "the ledger records no gross, fees or net for the trade"
    if any(t.get(k) is None for k in ("wing_width", "put_strike", "call_strike")):
        return "the condor's strikes or wing width are not recorded"
    if t["symbol"] not in SYMBOLS:
        return f"{t['symbol']} has no recorded quote history"
    if str(t["trade_date"]) < excursions.QUOTE_HISTORY_FROM:
        return excursions.BEFORE_QUOTES
    t0, t1 = excursions.as_et(t.get("entry_time")), excursions.as_et(t.get("exit_time"))
    if t0 is None or t1 is None:
        return "the trade's entry or exit time is not recorded"
    exits = {
        r["side"]: excursions.as_et(r["exit_time"])
        for r in conn.execute(
            "SELECT side, exit_time FROM ic_spread_legs WHERE ic_order_id = ?", (position_id,)
        )
        if r["exit_time"]
    }
    legs = _legs(t, exits, date.fromisoformat(str(t["trade_date"])))
    samples = [
        s
        for s in load(t["symbol"], t["trade_date"])
        if t0.timestamp() <= s["ts"] <= t1.timestamp() and s.get("dte") == 0
    ]
    if len(samples) < 2:
        return "fewer than two recorded quote samples between entry and exit"
    result = A.attribute(legs, _marks(samples, legs), clock=clock)
    totals = result["totals"]
    return {
        "position_id": position_id,
        "arm": record.get("arm"),
        "session": record.get("session"),
        "symbol": t["symbol"],
        "clock": clock,
        "samples": len(samples),
        "entry_time": t0.isoformat(),
        "exit_time": t1.isoformat(),
        "first_mark": excursions.as_et(samples[0]["ts"]).isoformat(),
        "last_mark": excursions.as_et(samples[-1]["ts"]).isoformat(),
        "coverage": _coverage(samples, t0, t1),
        "marked": totals["net"],
        "unmarked": gross - totals["net"],
        "gross": gross,
        "fees": record.get("fees"),
        "settlement": record.get("settlement"),
        "net": record.get("net_pnl"),
        "slippage_in_gross": record.get("slippage"),
        "over_bound": A.over_bound(totals),
        "attribution": result,
    }


def priced(conn, position_id: str, record: dict, load, *, steps: bool = False) -> dict | str:
    """One condor's `row` (what the store keeps; with `steps`, every step too), or the reason it
    cannot be read. A record the reader cannot make sense of is a reason, not a crash."""
    try:
        out = trade(conn, position_id, record, load)
    except (ValueError, KeyError, TypeError) as odd:
        return f"the record could not be read ({type(odd).__name__})"
    return out if isinstance(out, str) else row(out, steps=steps)


def _money(value) -> float | None:
    return None if value is None else round(value, 2)


def row(out: dict, *, steps: bool = False) -> dict:
    """One condor's result as `trade` gave it, to the cent: the marked path's rows add up and
    `unmarked` takes the rest of the ledger's gross. With `steps`, every step's row too."""
    rounded = A.cents(out["attribution"])
    totals = rounded["totals"]
    gross = round(out["gross"], 2)
    body = {
        "position_id": out["position_id"],
        "arm": out["arm"],
        "session": out["session"],
        "symbol": out["symbol"],
        **{k: totals[k] for k in (*A.FACTORS, "residual")},
        "theta_vega": totals["theta_vega"],
        "crossing_theta_vega": totals["crossing_theta_vega"],
        "marked": totals["net"],
        "unmarked": round(gross - totals["net"], 2),
        "gross": gross,
        "fees": _money(out["fees"]),
        "settlement": _money(out["settlement"]),
        "net": _money(out["net"]),
        "slippage_in_gross": _money(out["slippage_in_gross"]),
        "unpriced_leg_steps": totals["unpriced_leg_steps"],
        "samples": out["samples"],
        "entry_time": out["entry_time"],
        "exit_time": out["exit_time"],
        "first_mark": out["first_mark"],
        "last_mark": out["last_mark"],
        "coverage": out["coverage"],
        "over_bound": out["over_bound"],
        "over_bound_cause": A.worst_residual(rounded) if out["over_bound"] else None,
    }
    return {**body, **({"steps": rounded["steps"]} if steps else {})}
