"""`python -m cherrypick.core.attribution` -- Greek P&L attribution for MEIC's closed 0DTE condors.

Commands:
    trade --db PATH --position-id ID [--clock trading|calendar] [--history-db PATH] [--steps]
    summary --db PATH [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--clock trading|calendar] [--history-db PATH]

`trade` is one condor: its money laid out to add up (marked P&L split into theta, vega, delta, gamma,
vanna + charm and the residual; `unmarked`, the part of the ledger's gross outside the marks; gross;
fees; settlement; net) and, with `--steps`, every step. `summary` adds those per arm over a window,
counts the trades it could not read under their reason, and lists every trade whose residual is past
the stated bound. Read only: it opens the ledger and the quote history for reading and writes nothing.
Output is JSON; money is whole-position dollars, rounded to the cent so each row adds up.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter
from functools import lru_cache

from cherrypick.core import attribution as A
from cherrypick.core import excursions, ledgers, quotehistory
from cherrypick.core.attribution import meic

MONEY = (*A.FACTORS, "residual", "marked", "unmarked", "gross", "fees", "settlement", "net")


def _rounded(out: dict, steps: bool) -> dict:
    """One condor's result, to the cent: the marked path's rows add up, `unmarked` takes the rest."""
    rounded = A.cents(out["attribution"])
    totals = rounded["totals"]
    gross = round(out["gross"], 2)
    row = {
        **{k: totals[k] for k in (*A.FACTORS, "residual")},
        "theta_vega": totals["theta_vega"],
        "crossing_theta_vega": totals["crossing_theta_vega"],
        "marked": totals["net"],
        "unmarked": round(gross - totals["net"], 2),
        "gross": gross,
        "fees": None if out["fees"] is None else round(out["fees"], 2),
        "settlement": None if out["settlement"] is None else round(out["settlement"], 2),
        "net": None if out["net"] is None else round(out["net"], 2),
        "slippage_in_gross": None if out["slippage_in_gross"] is None else round(out["slippage_in_gross"], 2),
        "unpriced_leg_steps": totals["unpriced_leg_steps"],
        "samples": out["samples"],
        "over_bound": out["over_bound"],
    }
    base = {"position_id": out["position_id"], "arm": out["arm"], "session": out["session"]}
    return {**base, **row, **({"steps": rounded["steps"]} if steps else {})}


def _loader(history_db):
    return lru_cache(maxsize=2)(lambda symbol, day: quotehistory.session(symbol, day, history_db=history_db))


def cmd_trade(args) -> dict:
    try:
        with ledgers.open_window(args.db, "meic_ic") as (conn, records):
            record = next((r for r in records if str(r.get("position_id")) == args.position_id), None)
            if record is None:
                return {"ok": False, "error": f"no closed position {args.position_id!r}"}
            out = meic.trade(conn, args.position_id, record, _loader(args.history_db), clock=args.clock)
    except (ledgers.WindowRefused, sqlite3.Error) as refused:
        return {"ok": False, "error": str(refused)}
    if isinstance(out, str):
        return {"ok": True, "attributed": False, "reason": out}
    return {
        "ok": True,
        "attributed": True,
        **_clock_note(args.clock),
        **_rounded(out, args.steps),
    }


def _clock_note(clock: str) -> dict:
    note = {"clock": clock}
    if clock == A.TRADING:
        note |= {
            "overnight_fraction": A.OVERNIGHT_FRACTION,
            "non_trading_day_fraction": A.NON_TRADING_DAY_FRACTION,
        }
    return note


def cmd_summary(args) -> dict:
    try:
        with ledgers.open_window(args.db, "meic_ic", args.start, args.end) as (conn, records):
            load = _loader(args.history_db)
            arms: dict[str, dict] = {}
            not_read: Counter = Counter()
            listed = []
            for pid, record in excursions.unique_positions(records):
                try:
                    out = meic.trade(conn, pid, record, load, clock=args.clock)
                except (ValueError, KeyError, TypeError) as odd:
                    out = f"the record could not be read ({type(odd).__name__})"
                if isinstance(out, str):
                    not_read[out] += 1
                    continue
                row = _rounded(out, False)
                arm = arms.setdefault(
                    row["arm"] or "",
                    {"trades": 0, "settlement_not_recorded": 0, **{k: 0.0 for k in MONEY}, "theta_vega": 0.0},
                )
                arm["trades"] += 1
                for k in (*MONEY, "theta_vega"):
                    if row[k] is not None:
                        arm[k] = round(arm[k] + row[k], 2)
                arm["settlement_not_recorded"] += row["settlement"] is None
                if row["over_bound"]:
                    listed.append(
                        {k: row[k] for k in ("position_id", "arm", "session", "residual", "marked")}
                    )
    except (ledgers.WindowRefused, sqlite3.Error) as refused:
        return {"ok": False, "error": str(refused)}
    return {
        "ok": True,
        **_clock_note(args.clock),
        "residual_bound": {"fraction": A.RESIDUAL_BOUND_FRACTION, "floor": A.RESIDUAL_BOUND_FLOOR},
        "arms": arms,
        "not_read": dict(not_read),
        "over_bound": listed,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cherrypick.core.attribution", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("trade", "summary"):
        p = sub.add_parser(name)
        p.add_argument("--db", required=True)
        p.add_argument("--clock", choices=A.CLOCKS, default=A.TRADING)
        p.add_argument("--history-db", help="the quote history, if not the default")
        if name == "trade":
            p.add_argument("--position-id", required=True)
            p.add_argument("--steps", action="store_true", help="include every step")
        else:
            p.add_argument("--start")
            p.add_argument("--end")
    args = ap.parse_args(argv)
    result = {"trade": cmd_trade, "summary": cmd_summary}[args.cmd](args)
    print(json.dumps(result))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
