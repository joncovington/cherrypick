"""Item 177: a time spread's short rolled at 30 days, against closing the whole trade.

The declaration is research/items/item177.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: each ETF and standard monthly (the front) from 2016: the entry (the first trading session 45
  days or fewer before it), the decision (the first session 30 days or more after the entry), the end
  (the same again after the decision), the next monthly and the long's expiry, the first March, June,
  September or December monthly at least three monthlies past the front.
- `study`: three debit shapes opened at each entry's close. One still open at the decision, not stopped
  at half its debit, is closed or has its short rolled to the next monthly at the same strike, when
  manage's conditions allow. The row judged is what the roll adds to the close: the long and the new
  short from the decision to the end, on their value at the decision. The ETFs' rows in a cycle sum
  into one.
- Reported beside: the diagonals re-struck at 30 delta, and the trade closed and a fresh one opened.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date, timedelta

from cherrypick.core import calendar as cal
from cherrypick.core import fees, legbars
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import calendars, chainsource, checks, cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars on each shape's month rows, Holm across the three shapes. One read, no split.
#: The floor is 80 months: a month with no roll taken has no row.
RULE = {
    "t_bar": 2.0,
    "min_n": 80,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 177, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.10},
}

SPEC = {
    "names": ["SPY", "QQQ", "IWM"],
    "first_entry": "2016-01-04",
    "entry_days": 45,
    "held_days": 30,
    "long_months": 3,
    "stop": 0.50,
    "short_delta": 0.30,
    # manage's roll.diagonal_short, as shipped (packages/manage's rules.default.json).
    "min_credit": 0.10,
    "min_long_days": 45,
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    # Reported beside, never judged.
    "era": "2020-01-01",
    "cost_stress": 1.5,
    "cost_reported": 2.0,
}
SHAPES = ("calendar", "call_diagonal", "put_diagonal")
ARMS = SHAPES
#: The other uses of the same money at the decision, on the entries that rolled.
BESIDE = ("restrike", "fresh")
QUARTERLY = ("03", "06", "09", "12")
NOT_FETCHED = "not fetched"

CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/path_requests.json"},
    {
        "step": "fetch-sample",
        "kind": "fetch-chain-paths",
        "task_args": {"requests": "{results}/path_requests.json", "limit": 20},
    },
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {
        "step": "fetch-chains",
        "kind": "fetch-chain-paths",
        "task_args": {"requests": "{results}/path_requests.json"},
    },
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

# ------------------------------------------------------------------------------------------------
# Pure: the calendar.


def on_or_after(d: date) -> str:
    while not cal.is_trading_day(d):
        d += timedelta(days=1)
    return d.isoformat()


def long_expiry(monthlies: list[str], i: int) -> str | None:
    """The first March, June, September or December monthly at least `long_months` past the i-th. Those
    are listed most of a year ahead; a month between them often is not listed yet at the entry."""
    return next((e for e in monthlies[i + SPEC["long_months"] :] if e[5:7] in QUARTERLY), None)


def plan_entries(names: list[str], today: date) -> dict:
    """Every name's monthly entries from `first_entry` whose end is before `today`."""
    first = date.fromisoformat(SPEC["first_entry"])
    ms = [e.isoformat() for e in calendars.monthlies_between(first, today + timedelta(days=400))]
    held = timedelta(days=SPEC["held_days"])
    cycles = []
    for i, e in enumerate(ms[:-1]):
        entry = on_or_after(date.fromisoformat(e) - timedelta(days=SPEC["entry_days"]))
        decide = on_or_after(date.fromisoformat(entry) + held)
        end = on_or_after(date.fromisoformat(decide) + held)
        if entry < SPEC["first_entry"] or end >= today.isoformat():
            continue
        cycles.append({
            "expiry": e,
            "next": ms[i + 1],
            "long": long_expiry(ms, i),
            "fresh_long": long_expiry(ms, i + 1),
            "entry": entry,
            "decide": decide,
            "end": end,
        })  # fmt: skip
    entries = [{"symbol": s, **c} for s in names for c in cycles]
    reqs = [
        {"symbol": c["symbol"], "expiration": exp, "start": start, "through": through}
        for c in entries
        for exp, start, through in (
            (c["expiry"], c["entry"], c["decide"]),
            (c["next"], c["decide"], c["end"]),
            (c["long"], c["entry"], c["end"]),
            (c["fresh_long"], c["decide"], c["end"]),
        )
        if (exp, start) != (c["long"], c["decide"])  # the long's own path already covers it
    ]
    return {"spec": SPEC, "entries": entries, "requests": reqs}


# ------------------------------------------------------------------------------------------------
# Pure: the shapes.


def _mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


def meets_floor(chain) -> bool:
    f = SPEC["floor"]
    qs = [q for side in chain.by.values() for q in side.values()]
    if not qs:
        return False
    two = sum(1 for q in qs if legbars.two_sided(q)) / len(qs)
    return two >= f["min_two_sided"] and min(len(chain.by["C"]), len(chain.by["P"])) >= f["min_strikes"]


def usable(chain) -> str | None:
    if chain is None:
        return "no chain"
    if chain is NOT_FETCHED:
        return NOT_FETCHED
    if not meets_floor(chain):
        return "below floor"
    if chain.forward is None:
        return "no forward"
    return None


def leg(q: dict, right: str, qty: int, where: str) -> dict:
    return {
        "right": right,
        "strike": q["strike"],
        "qty": qty,
        "where": where,
        "q0": dict(q),
        "q": dict(q),
        "last": _mid(q),
    }


def atm(chain, right: str, also=None) -> float | None:
    """The `right` strike nearest the forward, two-sided here (and in `also` when given)."""
    none = {"bid": 0, "ask": 0}
    ks = [
        k for k, q in chain.by[right].items()
        if legbars.two_sided(q) and (also is None or legbars.two_sided(also.by[right].get(k) or none))
    ]  # fmt: skip
    return min(ks, key=lambda k: (abs(k - chain.forward), k)) if ks else None


def open_shape(shape: str, front, back) -> list[dict] | None:
    """The shape's legs at entry, or None when the chain cannot make it."""
    if shape == "calendar":
        k = atm(front, "C", back)
        if k is None:
            return None
        return [leg(front.by["C"][k], "C", -1, "short"), leg(back.by["C"][k], "C", +1, "long")]
    right = "C" if shape == "call_diagonal" else "P"
    s, k = front.nearest(right, SPEC["short_delta"]), atm(back, right)
    if s is None or k is None or not legbars.two_sided(s):
        return None
    if (k >= s["strike"]) if right == "C" else (k <= s["strike"]):
        return None
    return [leg(s, right, -1, "short"), leg(back.by[right][k], right, +1, "long")]


def value(legs: list[dict]) -> float:
    return sum(100.0 * lg["qty"] * lg["last"] for lg in legs)


def remark(legs: list[dict], ons: dict, s: str) -> None:
    """Each leg at the session's mid; a leg not quoted on both sides keeps its last."""
    for lg in legs:
        ch = ons[lg["where"]](s)
        q = ch.by[lg["right"]].get(lg["strike"]) if ch not in (None, NOT_FETCHED) else None
        if q is not None and common.two_sided(q):
            lg["last"], lg["q"] = _mid(q), dict(q)


def costs(symbol: str, legs: list[dict], quotes: str, closing: bool) -> float:
    n = sum(abs(lg["qty"]) for lg in legs)
    sells = sum(abs(lg["qty"]) for lg in legs if (lg["qty"] < 0) != closing)
    fee = (fees.ic_close_fee if closing else fees.ic_open_fee)(symbol, 1, legs=n, sell_legs=sells, ndigits=4)
    return fee + sum(fees.slippage_dollars([lg[quotes]], abs(lg["qty"]), {}, symbol=symbol) for lg in legs)


def hold(legs: list[dict], sessions: list[str], ons: dict, end: str, capital: float) -> tuple:
    """Marked at each close: (session, why, value, legs) at the first close with a loss of `stop` of
    `capital`, else at `end` (or the last stored session before it)."""
    last = None
    for s in sessions:
        if s > end:
            break
        remark(legs, ons, s)
        last = s
        if value(legs) - capital <= -SPEC["stop"] * capital:
            return s, "half the capital", value(legs), legs
    return last, "held to the end" if last == end else "last stored session", value(legs), legs


def refused(shape: str, long_leg: dict, old: dict, new_mid: float, debit: float) -> str | None:
    """manage's conditions on a roll at the same strike: the credit floor, and on a diagonal the short
    beyond the long's breakeven with the roll's credit counted. The 45 days are the plan's."""
    credit = new_mid - old["last"]
    if credit < SPEC["min_credit"]:
        return "credit under the floor"
    if shape == "calendar":
        return None
    side = 1 if old["right"] == "C" else -1
    line = long_leg["strike"] + side * (debit / 100.0 - credit)
    return "short inside the breakeven" if (old["strike"] - line) * side < 0 else None


def leg_delta(legs: list[dict], chains_at: dict) -> float:
    return sum(100.0 * lg["qty"] * (chains_at[lg["where"]].delta(lg["q0"]) or 0.0) for lg in legs)


def carry(c: dict, legs: list[dict], ons: dict, sessions: list[str], extra_cost: float) -> dict | None:
    """One position from the decision's close to the end, on its value there. `extra_cost` is what it
    pays at the decision beyond the plain close. None when it has no value to hold."""
    capital = value(legs)
    if capital <= 0:
        return None
    at = {k: on(c["decide"]) for k, on in ons.items()}
    delta = leg_delta(legs, at)
    fwd0 = at["long"].forward
    after = [s for s in sessions if s > c["decide"]]
    s, why, v, held = hold(legs, after, ons, c["end"], capital)
    s = s or c["decide"]
    end = ons["long"](s)
    return {
        "gross": v - capital,
        "cost": extra_cost + costs(c["symbol"], held, "q", True),
        "why": why,
        "exit": s,
        "bp": capital,
        "delta": delta,
        "fwd0": fwd0,
        "fwd1": (end.forward if end not in (None, NOT_FETCHED) else None) or fwd0,
        "days": max(calendars.days_between(c["decide"], s), 1),
    }


def fresh_leg(lg: dict, q: dict) -> dict:
    """`lg` as it stands at the decision: quoted there when it is, else at its last mid."""
    return leg(q, lg["right"], lg["qty"], lg["where"]) if common.two_sided(q) else dict(lg)


def decide(shape: str, c: dict, held: list[dict], debit: float, reads: dict) -> dict:
    """What the roll adds to the close at the decision, and the two other uses of the money."""
    sym = c["symbol"]
    short, long_leg = held
    nxt, lng = reads["next"][1](c["decide"]), reads["long"][1](c["decide"])
    why = usable(nxt) or usable(lng)
    if why:
        return {"skip": f"at the roll: {why}"}
    q = nxt.by[short["right"]].get(short["strike"])
    if q is None or not legbars.two_sided(q):
        return {"rule_skip": "strike not quoted in the next monthly"}
    no = refused(shape, long_leg, short, _mid(q), debit)
    if no:
        return {"rule_skip": no}
    now = fresh_leg(long_leg, lng.by[long_leg["right"]].get(long_leg["strike"]))
    ons = {"short": reads["next"][1], "long": reads["long"][1]}
    sessions = reads["long"][0]
    # Both ways buy the old short back. The close also sells the long here; the roll sells it later.
    saved = costs(sym, held, "q", True) - costs(sym, [short], "q", True)

    def rolled(quote: dict) -> dict | None:
        new = leg(quote, short["right"], -1, "short")
        return carry(c, [new, dict(now)], ons, sessions, costs(sym, [new], "q0", False) - saved)

    roll = rolled(q)
    if roll is None:
        return {"rule_skip": "no value left after the roll"}
    out = {"roll": roll, "state": "up" if value(held) >= debit else "down"}
    if shape != "calendar":
        k = nxt.nearest(short["right"], SPEC["short_delta"])
        side = 1 if short["right"] == "C" else -1
        if k is not None and legbars.two_sided(k) and (k["strike"] - long_leg["strike"]) * side > 0:
            out["restrike"] = rolled(k)
    f_sessions, f_on = reads["fresh_long"]
    fl = f_on(c["decide"])
    if usable(fl) is None:
        legs = open_shape(shape, nxt, fl)
        if legs is not None:
            f_ons = {"short": reads["next"][1], "long": f_on}
            out["fresh"] = carry(c, legs, f_ons, f_sessions, costs(sym, legs, "q0", False))
    return out


def run_entry(c: dict, chains) -> dict:
    """Each shape on one entry, to the decision and past it. `chains(symbol, expiry)` ->
    (sessions, chain_on)."""
    sym = c["symbol"]
    reads = {k: chains(sym, c[k]) for k in ("expiry", "next", "long", "fresh_long")}
    f0, l0 = reads["expiry"][1](c["entry"]), reads["long"][1](c["entry"])
    why = usable(f0) or usable(l0)
    if why:
        return {"skip": why}
    ons = {"short": reads["expiry"][1], "long": reads["long"][1]}
    after = [s for s in reads["long"][0] if s > c["entry"]]
    out: dict[str, dict] = {}
    for shape in SHAPES:
        legs = open_shape(shape, f0, l0)
        if legs is None:
            out[shape] = {"skip": "no legs"}
            continue
        debit = value(legs)
        if debit <= 0:
            out[shape] = {"rule_skip": "no debit"}
            continue
        s, ended, _, held = hold(legs, after, ons, c["decide"], debit)
        if ended == "half the capital":
            out[shape] = {"rule_skip": "stopped before the decision"}
        elif s != c["decide"]:
            out[shape] = {"skip": "no session at the decision"}
        else:
            out[shape] = decide(shape, c, held, debit, reads)
    return out


# ------------------------------------------------------------------------------------------------
# Pure: the rows.


def name_row(c: dict, a: dict, rate: float, state: str, mult: float = 1.0) -> dict:
    return {
        "entry": c["decide"],
        "cycle": c["expiry"],
        "symbol": c["symbol"],
        "net": round(a["gross"] - mult * a["cost"], 2),
        "bp": round(a["bp"], 2),
        "days": a["days"],
        "rate": rate,
        "financed": checks.financed_delta(a["delta"], a["fwd0"], a["fwd1"], a["bp"], rate, a["days"]),
        "why": a["why"],
        "state": state,
    }


def month_rows(rows: list[dict]) -> list[dict]:
    """Every name's trade in a cycle summed into one row, dated the cycle's decision. Net, buying
    power and financed delta add; the days are weighted by buying power and the rate by buying power
    and days, so the bill the kit charges the month equals the sum of its trades' bills."""
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["cycle"], []).append(r)
    out = []
    for cycle in sorted(by):
        rs = by[cycle]
        bp = sum(r["bp"] for r in rs)
        bd = sum(r["bp"] * r["days"] for r in rs)
        days = bd / bp if bp else 1.0
        rate = sum(r["bp"] * r["days"] * r["rate"] for r in rs) / bd if bd else 0.0
        out.append({
            "date": min(r["entry"] for r in rs),
            "cycle": cycle,
            "names": len(rs),
            "net": round(sum(r["net"] for r in rs), 2),
            "bp": round(bp, 2),
            "days": days,
            "rate": rate,
            "financed": round(sum(r["financed"] for r in rs), 2),
        })  # fmt: skip
    return out


# ------------------------------------------------------------------------------------------------
# The plan and the study.


def requests() -> list[dict]:
    doc = plan_entries(SPEC["names"], date.today())
    write_text_atomic(common.out_dir(177) / "plan.json", json.dumps(doc))
    return doc["requests"]


def trading_days(start: str, through: str) -> list[str]:
    d, end, out = date.fromisoformat(start), date.fromisoformat(through), []
    while d <= end:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def chain_reader(inputs, conn, tick=None):
    seen: dict[tuple, tuple] = {}

    def chains(symbol: str, expiry: str):
        key = (symbol, expiry)
        if key not in seen:
            sessions = sorted({s for a, b in inputs.windows.get(key, []) for s in trading_days(a, b)})
            cache: dict[str, object] = {}

            def chain_on(s: str, symbol=symbol, expiry=expiry, cache=cache):
                if s not in cache:
                    if tick is not None:
                        tick(s)
                    try:
                        ch = inputs.chain(conn, symbol, s, expiry)
                    except KeyError:
                        ch = NOT_FETCHED
                    if ch is None:
                        st = conn.execute(
                            "SELECT status FROM eod_chain_paths WHERE symbol = ? AND expiration = ?",
                            (symbol, expiry),
                        ).fetchone()
                        ch = None if st and st[0] == "empty" else NOT_FETCHED
                    cache[s] = ch
                return cache[s]

            seen[key] = (sessions, chain_on)
        return seen[key]

    return chains


STRESSES = (
    (f"costs x{SPEC['cost_stress']}", SPEC["cost_stress"]),
    (f"costs x{SPEC['cost_reported']}", SPEC["cost_reported"]),
)


def trades(inputs, conn, rep: core_progress.Reporter) -> common.Fills:
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {(s, e) for s, e, _, _ in inputs.keys}
    legs_of = ("expiry", "next", "long", "fresh_long")
    entries = [c for c in doc["entries"] if all((c["symbol"], c[k]) in declared for k in legs_of)]
    rate = common.rate_reader(10)
    chains = chain_reader(inputs, conn, lambda s: rep.at("entries", s))
    rep.split("entries", [c["symbol"] for c in entries], unit="entries")
    rows: dict[str, list[dict]] = {a: [] for a in ARMS}
    beside: dict[str, list[dict]] = {f"{s}@{b}": [] for s in SHAPES for b in BESIDE}
    stressed: dict[str, list[dict]] = {f"{s}@{w}": [] for s in SHAPES for w, _ in STRESSES}
    coverage = {a: {"eligible": [], "skipped": []} for a in ARMS}
    skips: Counter = Counter()
    for c in entries:
        got = run_entry(c, chains)
        for shape in SHAPES:
            g = got if "skip" in got else got[shape]
            if "rule_skip" in g:
                skips[f"{shape}: {g['rule_skip']}"] += 1
                continue
            coverage[shape]["eligible"].append(c["decide"])
            if "skip" in g:
                skips[f"{shape}: {g['skip']}"] += 1
                coverage[shape]["skipped"].append(c["decide"])
                continue
            r = rate(c["decide"])
            rows[shape].append(name_row(c, g["roll"], r, g["state"]))
            for b in BESIDE:
                if g.get(b):
                    beside[f"{shape}@{b}"].append(name_row(c, g[b], r, g["state"]))
            for w, mult in STRESSES:
                stressed[f"{shape}@{w}"].append(name_row(c, g["roll"], r, g["state"], mult))
        rep.advance("entries", key=c["symbol"], current=c["entry"])
    extra = {
        "coverage": coverage,
        "per_trade": rows,
        "beside": beside,
        "stressed": stressed,
        "skips": dict(skips),
        "planned": len(doc["entries"]),
    }
    return common.Fills({a: month_rows(rs) for a, rs in rows.items()}, extra=extra)


def report(rows: list[dict]) -> dict:
    """Counts, money, the net beyond the financed delta and the return on capital, over any rows."""
    bp = sum(r["bp"] for r in rows)
    net = sum(r["net"] for r in rows)
    return {
        "n": len(rows),
        "net": round(net, 2),
        "beyond_delta": round(net - sum(r["financed"] for r in rows), 2),
        "won": sum(1 for r in rows if r["net"] > 0),
        "return_on_capital": round(net / bp, 4) if bp else None,
        "closed": dict(Counter(r.get("why", "month") for r in rows)),
    }


def cuts(rows: list[dict]) -> dict:
    """Trades in all, each ETF alone, either side of `era`, and by the trade's state at the decision."""
    return {
        "all": report(rows),
        "by_name": {s: report([r for r in rows if r["symbol"] == s]) for s in SPEC["names"]},
        "before_era": report([r for r in rows if r["entry"] < SPEC["era"]]),
        "from_era": report([r for r in rows if r["entry"] >= SPEC["era"]]),
        "up_at_the_decision": report([r for r in rows if r["state"] == "up"]),
        "down_at_the_decision": report([r for r in rows if r["state"] == "down"]),
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": 177, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    for key in ("per_trade", "beside", "stressed"):
        doc[key] = {k: cuts(rows) for k, rows in (extra.get(key) or {}).items()}
    for k in ("skips", "planned"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 177, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
