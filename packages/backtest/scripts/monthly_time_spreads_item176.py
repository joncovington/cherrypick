"""Item 176: monthly calendars and diagonals on SPY, QQQ and IWM, with a half-debit exit and a 30-day limit.

The declaration is research/items/item176.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: each ETF and standard monthly from 2016: its entry (the first trading session 45 days or
  fewer before it), the next monthly and the session before the front expiry. One chain request per
  name and expiry, entry through that session.
- `study`: three debit shapes opened at each entry's close (a call calendar at the money, a call
  diagonal and its mirror in puts, each short the front's 30-delta option over the next monthly's at the
  money), every one taken at a gain of a quarter of its debit, and four exits on the same trades:
  `hold` to the session before the front expiry, `half` at a loss of half the debit, `day30` at 30
  days held, `rules` at whichever comes first. The ETFs' trades in a cycle sum into one row. Each shape
  under `rules` is judged on its own rows, and `half` and `day30` against `hold` on the same trades.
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

#: The kit's three bars on each shape's month rows under `rules`, Holm across the three shapes. One
#: read from 2016, no split.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 176, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.10},
}

#: Each exit against `hold` on the same trades: capital and tail, no delta and no Holm (each answers its
#: own question, and neither is chosen among the others).
EXIT_RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 176, "max_ratio": 2.0},
    "delta": False,
    "splits": [],
    "coverage": {"max_skipped_share": 0.10},
}

SPEC = {
    "names": ["SPY", "QQQ", "IWM"],
    "first_entry": "2016-01-04",
    "entry_days": 45,
    "held_days": 30,
    "target": 0.25,
    "stop": 0.50,
    "short_delta": 0.30,
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    # Reported beside, never judged: the trades a small account could size.
    "small_debit": 500.0,
    "era": "2020-01-01",
    "cost_stress": 1.5,
    "cost_reported": 2.0,
}
SHAPES = ("calendar", "call_diagonal", "put_diagonal")
EXITS = ("hold", "half", "day30", "rules")
AGAINST_HOLD = ("half", "day30")
PAIRED = tuple(f"{s}:{e}" for s in SHAPES for e in AGAINST_HOLD)
ARMS = (*SHAPES, *PAIRED)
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


def before(expiry: str) -> str:
    """The trading session before the expiry's own last session."""
    d = date.fromisoformat(expiry)
    while not cal.is_trading_day(d):
        d -= timedelta(days=1)
    d -= timedelta(days=1)
    while not cal.is_trading_day(d):
        d -= timedelta(days=1)
    return d.isoformat()


def plan_entries(names: list[str], today: date) -> dict:
    """Every name's monthly entries from `first_entry` whose last session is before `today`."""
    first = date.fromisoformat(SPEC["first_entry"])
    ms = [e.isoformat() for e in calendars.monthlies_between(first, today + timedelta(days=60))]
    cycles = []
    for e, nxt in zip(ms, ms[1:], strict=False):
        entry = on_or_after(date.fromisoformat(e) - timedelta(days=SPEC["entry_days"]))
        c = {
            "expiry": e,
            "back": nxt,
            "entry": entry,
            "day30": on_or_after(date.fromisoformat(entry) + timedelta(days=SPEC["held_days"])),
            "last": before(e),
        }
        if c["entry"] >= SPEC["first_entry"] and c["last"] < today.isoformat():
            cycles.append(c)
    entries = [{"symbol": s, **c} for s in names for c in cycles]
    reqs = [
        {"symbol": c["symbol"], "expiration": exp, "start": c["entry"], "through": c["last"]}
        for c in entries
        for exp in (c["expiry"], c["back"])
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
        return [leg(front.by["C"][k], "C", -1, "front"), leg(back.by["C"][k], "C", +1, "back")]
    right = "C" if shape == "call_diagonal" else "P"
    s, k = front.nearest(right, SPEC["short_delta"]), atm(back, right)
    if s is None or k is None or not legbars.two_sided(s):
        return None
    if (k >= s["strike"]) if right == "C" else (k <= s["strike"]):
        return None
    return [leg(s, right, -1, "front"), leg(back.by[right][k], right, +1, "back")]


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


def walk(legs: list[dict], sessions: list[str], ons: dict, c: dict, debit: float) -> dict:
    """One walk of the marks, the session each exit leaves on: {exit: (session, why, value, legs)}. Every
    exit takes a gain of `target` of the debit at a close; `half` closes at a loss of `stop` of it,
    `day30` at 30 days held, `rules` at either; `hold` at the session before the front expiry."""
    out: dict[str, tuple] = {}
    last = c["entry"]
    for s in sessions:
        if s > c["last"]:
            break
        remark(legs, ons, s)
        v, last = value(legs), s
        gain = v - debit
        for e in EXITS:
            if e in out:
                continue
            why = None
            if gain >= SPEC["target"] * debit:
                why = "target"
            elif e in ("half", "rules") and gain <= -SPEC["stop"] * debit:
                why = "half the debit"
            elif e in ("day30", "rules") and s >= c["day30"]:
                why = "30 days held"
            elif s == c["last"]:
                why = "before expiry"
            if why:
                out[e] = (s, why, v, [dict(lg) for lg in legs])
        if len(out) == len(EXITS):
            break
    for e in EXITS:
        if e not in out:
            out[e] = (last, "last stored session", value(legs), [dict(lg) for lg in legs])
    return out


def run_entry(c: dict, chains) -> dict:
    """Each shape's four exits on one entry. `chains(symbol, expiry)` -> (sessions, chain_on)."""
    sym = c["symbol"]
    f_sessions, f_on = chains(sym, c["expiry"])
    _, b_on = chains(sym, c["back"])
    f0, b0 = f_on(c["entry"]), b_on(c["entry"])
    why = usable(f0) or usable(b0)
    if why:
        return {"skip": why}
    ons = {"front": f_on, "back": b_on}
    after = [s for s in f_sessions if s > c["entry"]]
    out: dict[str, dict] = {}
    for shape in SHAPES:
        legs = open_shape(shape, f0, b0)
        if legs is None:
            out[shape] = {"skip": "no legs"}
            continue
        debit = value(legs)
        if debit <= 0:
            out[shape] = {"rule_skip": "no debit"}
            continue
        open_cost = costs(sym, legs, "q0", False)
        delta = sum(100.0 * lg["qty"] * (ons[lg["where"]](c["entry"]).delta(lg["q0"]) or 0.0) for lg in legs)
        exits = {}
        for e, (s, why_, v, held) in walk([dict(lg) for lg in legs], after, ons, c, debit).items():
            ch1 = f_on(s)
            exits[e] = {
                "gross": v - debit,
                "cost": open_cost + costs(sym, held, "q", True),
                "exit": s,
                "why": why_,
                "bp": debit,
                "delta": delta,
                "fwd0": f0.forward,
                "fwd1": (ch1.forward if ch1 not in (None, NOT_FETCHED) else None) or f0.forward,
                "days": max(calendars.days_between(c["entry"], s), 1),
            }
        out[shape] = exits
    return out


# ------------------------------------------------------------------------------------------------
# Pure: the rows.


def name_row(c: dict, a: dict, rate: float, mult: float = 1.0) -> dict:
    return {
        "entry": c["entry"],
        "cycle": c["expiry"],
        "symbol": c["symbol"],
        "net": round(a["gross"] - mult * a["cost"], 2),
        "bp": round(a["bp"], 2),
        "days": a["days"],
        "rate": rate,
        "financed": checks.financed_delta(a["delta"], a["fwd0"], a["fwd1"], a["bp"], rate, a["days"]),
        "why": a["why"],
    }


def paired(rule: dict, hold: dict) -> dict:
    """The exit's trade less hold's on the same entry. The days are the exit's less hold's, so the bill
    the kit charges is the difference of the two bills: leaving early gives the money back."""
    return {
        **{k: rule[k] for k in ("entry", "cycle", "symbol", "bp", "rate", "why")},
        "net": round(rule["net"] - hold["net"], 2),
        "days": rule["days"] - hold["days"],
        "financed": 0.0,
    }


def month_rows(rows: list[dict]) -> list[dict]:
    """Every name's trade in a cycle summed into one row, dated the cycle's declared entry. Net, buying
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
    write_text_atomic(common.out_dir(176) / "plan.json", json.dumps(doc))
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
    entries = [
        c
        for c in doc["entries"]
        if (c["symbol"], c["expiry"]) in declared and (c["symbol"], c["back"]) in declared
    ]
    rate = common.rate_reader(10)
    chains = chain_reader(inputs, conn, lambda s: rep.at("entries", s))
    rep.split("entries", [c["symbol"] for c in entries], unit="entries")
    rows: dict[str, list[dict]] = {a: [] for a in ARMS}
    per_exit: dict[str, list[dict]] = {f"{s}@{e}": [] for s in SHAPES for e in EXITS}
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
            mine = (shape, *(f"{shape}:{e}" for e in AGAINST_HOLD))
            for a in mine:
                coverage[a]["eligible"].append(c["entry"])
            if "skip" in g:
                skips[f"{shape}: {g['skip']}"] += 1
                for a in mine:
                    coverage[a]["skipped"].append(c["entry"])
                continue
            r = rate(c["entry"])
            own = {e: name_row(c, g[e], r) for e in EXITS}
            rows[shape].append(own["rules"])
            for e in EXITS:
                per_exit[f"{shape}@{e}"].append(own[e])
            for e in AGAINST_HOLD:
                rows[f"{shape}:{e}"].append(paired(own[e], own["hold"]))
            for w, mult in STRESSES:
                stressed[f"{shape}@{w}"].append(name_row(c, g["rules"], r, mult))
        rep.advance("entries", key=c["symbol"], current=c["entry"])
    extra = {
        "coverage": coverage,
        "per_exit": per_exit,
        "stressed": stressed,
        "skips": dict(skips),
        "planned": len(doc["entries"]),
    }
    return common.Fills({a: month_rows(rs) for a, rs in rows.items()}, extra=extra)


def report(rows: list[dict]) -> dict:
    """Counts, money and return on the debit, over any rows."""
    bp = sum(r["bp"] for r in rows)
    net = sum(r["net"] for r in rows)
    return {
        "n": len(rows),
        "net": round(net, 2),
        "won": sum(1 for r in rows if r["net"] > 0),
        "return_on_debit": round(net / bp, 4) if bp else None,
        "closed": dict(Counter(r.get("why", "month") for r in rows)),
    }


def cuts(rows: list[dict]) -> dict:
    """One shape and exit's trades, each ETF alone, either side of `era`, and the small debits."""
    return {
        "all": report(rows),
        "by_name": {s: report([r for r in rows if r["symbol"] == s]) for s in SPEC["names"]},
        "before_era": report([r for r in rows if r["entry"] < SPEC["era"]]),
        "from_era": report([r for r in rows if r["entry"] >= SPEC["era"]]),
        "small_debit": report([r for r in rows if r["bp"] <= SPEC["small_debit"]]),
    }


def judge(arms: dict[str, list[dict]], coverage: dict) -> dict:
    """The kit's block: the shapes by `RULE`, each exit against hold by `EXIT_RULE`, one set of arms."""

    def part(rule: dict, names) -> dict:
        return study_run.with_reasons(
            kit_rule.evaluate(rule, {a: arms[a] for a in names}, coverage={a: coverage[a] for a in names})
        )

    block, exits = part(RULE, SHAPES), part(EXIT_RULE, PAIRED)
    block["arms"] = {**block["arms"], **exits["arms"]}
    block["verdict"] = {a: b["verdict"] for a, b in block["arms"].items()}
    if "coverage" in block:
        block["coverage"] = {**block["coverage"], **exits["coverage"]}
    return block


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = judge(arms, coverage)
    doc = {"licence": common.LICENSE, "item": 176, **block, "exit_rule": EXIT_RULE}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    for key in ("per_exit", "stressed"):
        doc[key] = {k: cuts(rows) for k, rows in (extra.get(key) or {}).items()}
    for k in ("skips", "planned"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 176, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
