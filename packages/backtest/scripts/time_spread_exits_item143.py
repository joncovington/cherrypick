"""Item 143: exits for debit calendars, diagonals and butterflies against holding to expiry.

The declaration is research/items/item143.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: the names (the options-tradable list today, leveraged, inverse and volatility funds left out:
  hindsight) and each standard monthly from 2020 whose expiry has passed: its entry (the first trading
  session 45 days or fewer before it) and the next monthly. One chain request per name and expiry,
  entry through the front monthly's expiry.
- `study`: three debit shapes opened at each entry's close (a call calendar at the money, a call
  diagonal short the front's 30-delta call over the next monthly's at-the-money call, a long call
  butterfly at the money with wings about 5% away), every one taken at a gain of a quarter of its
  debit, and four exits on the same trades: `hold` to the front expiry, `t21` closed at 21 days,
  `stop` closed at a loss of a quarter of the debit, `both`. Each rule is judged against `hold` on the
  same trades (the paired difference read by the declared RULE); a pass must also hold in both name
  halves.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date, timedelta

from cherrypick.core import calendar as cal
from cherrypick.core import fees, legbars
from cherrypick.core import progress as core_progress
from cherrypick.core import robustness as core_robustness
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import calendars, chainsource, checks, cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's bars on each rule's paired difference from `hold` (net = the rule's net less hold's on the
#: same trade, bp = its debit, no delta: the two exits hold the same position until one leaves). One
#: run from 2020, no split.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 143},
    "delta": False,
    "splits": [],
    "coverage": {"max_skipped_share": 0.10},
}

#: Each shape and exit read on its own trades, reported beside, never judged.
ABSOLUTE_RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 2_000, "seed": 143},
    "delta": True,
    "splits": [],
}

SPEC = {
    "first_entry": "2020-01-02",
    "entry_days": 45,
    "close_days": 21,
    "target": 0.25,
    "stop": 0.25,
    "diagonal_short_delta": 0.30,
    "fly_wing": 0.05,
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    "cost_stress": 1.5,
    "cost_reported": 2.0,
}
SHAPES = ("calendar", "diagonal", "butterfly")
EXITS = ("hold", "t21", "stop", "both")
RULES = ("t21", "stop", "both")
ARMS = tuple(f"{s}:{r}" for s in SHAPES for r in RULES)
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


def on_or_before(d: date) -> str:
    while not cal.is_trading_day(d):
        d -= timedelta(days=1)
    return d.isoformat()


def plan_entries(names: list[str], today: date) -> dict:
    """Every name's monthly entries from `first_entry` whose front expiry is before `today`."""
    first = date.fromisoformat(SPEC["first_entry"])
    ms = [e.isoformat() for e in calendars.monthlies_between(first, today + timedelta(days=60))]
    cycles = []
    for e, nxt in zip(ms, ms[1:], strict=False):
        f = date.fromisoformat(e)
        c = {
            "expiry": e,
            "back": nxt,
            "entry": on_or_after(f - timedelta(days=SPEC["entry_days"])),
            "t21": on_or_after(f - timedelta(days=SPEC["close_days"])),
            "last": on_or_before(f),
        }
        if c["entry"] >= SPEC["first_entry"] and c["last"] < today.isoformat():
            cycles.append(c)
    entries = [{"symbol": s, **c} for s in names for c in cycles]
    reqs = []
    for c in entries:
        for exp in (c["expiry"], c["back"]):
            reqs.append({"symbol": c["symbol"], "expiration": exp, "start": c["entry"], "through": c["last"]})
    return {"spec": SPEC, "entries": entries, "requests": reqs}


# ------------------------------------------------------------------------------------------------
# Pure: the IV report (reported beside, never judged).


def atm_iv(chain) -> float | None:
    """The chain's at-the-money implied volatility: the two-sided call nearest the forward's."""
    if chain in (None, NOT_FETCHED) or not chain.forward:
        return None
    ks = [k for k, q in chain.by["C"].items() if legbars.two_sided(q)]
    if not ks:
        return None
    return chain.iv(chain.by["C"][min(ks, key=lambda k: (abs(k - chain.forward), k))])


def iv_report(rows: list[dict]) -> dict:
    """Each arm's trades by entry IV against the name's own entries (its lower, middle and upper third,
    read over the whole sample: hindsight, a report only) and by whether IV rose or fell to the exit:
    trades, net and return on risk in each."""
    by_name: dict[str, list[float]] = {}
    for r in rows:
        if r.get("iv0") is not None:
            by_name.setdefault(r.get("symbol") or "", []).append(r["iv0"])

    def third(r):
        ivs = sorted(by_name.get(r.get("symbol") or "", []))
        if r.get("iv0") is None or len(ivs) < 3:
            return "unknown"
        rank = sum(1 for x in ivs if x < r["iv0"]) / len(ivs)
        return "low" if rank < 1 / 3 else "middle" if rank < 2 / 3 else "high"

    def move(r):
        if r.get("iv0") is None or r.get("iv1") is None:
            return "unknown"
        return "rose" if r["iv1"] > r["iv0"] else "fell"

    def cut(key):
        out: dict[str, dict] = {}
        for r in rows:
            g = out.setdefault(key(r), {"n": 0, "net": 0.0, "bp": 0.0})
            g["n"] += 1
            g["net"] += r["net"]
            g["bp"] += r["bp"]
        return {
            k: {
                "n": g["n"],
                "net": round(g["net"], 2),
                "return_on_risk": round(g["net"] / g["bp"], 4) if g["bp"] else None,
            }
            for k, g in sorted(out.items())
        }

    return {"entry_iv": cut(third), "iv_change": cut(move)}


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


def leg(q: dict, qty: int, where: str) -> dict:
    return {
        "right": "C",
        "strike": q["strike"],
        "qty": qty,
        "where": where,
        "q0": dict(q),
        "q": dict(q),
        "last": _mid(q),
    }


def atm(chain, also=None) -> float | None:
    """The call strike nearest the forward, two-sided here (and in `also` when given)."""
    none = {"bid": 0, "ask": 0}
    ks = [
        k for k, q in chain.by["C"].items()
        if legbars.two_sided(q) and (also is None or legbars.two_sided(also.by["C"].get(k) or none))
    ]  # fmt: skip
    return min(ks, key=lambda k: (abs(k - chain.forward), k)) if ks else None


def open_shape(shape: str, front, back) -> list[dict] | None:
    """The shape's legs at entry, or None when the chain cannot make it."""
    if shape == "calendar":
        k = atm(front, back)
        return None if k is None else [leg(front.by["C"][k], -1, "front"), leg(back.by["C"][k], +1, "back")]
    if shape == "diagonal":
        s = front.nearest("C", SPEC["diagonal_short_delta"])
        k = atm(back)
        if s is None or k is None or not legbars.two_sided(s) or k >= s["strike"]:
            return None
        return [leg(s, -1, "front"), leg(back.by["C"][k], +1, "back")]
    k = atm(front)
    if k is None:
        return None
    want = SPEC["fly_wing"] * front.forward
    # The wings are the chain's own strike keys: each strike below the body pairs with the strike within
    # a tenth of a cent of its mirror, never a key rebuilt from a rounded width.
    ks = sorted(front.by["C"])
    pairs = []
    for x in ks:
        if x < k:
            y = min(ks, key=lambda z: abs(z - (2 * k - x)))
            if abs(y - (2 * k - x)) < 0.001:
                pairs.append((k - x, x, y))
    pairs.sort(key=lambda p: (abs(p[0] - want), p[0]))
    for _, xl, xh in pairs:
        lo, hi = front.by["C"][xl], front.by["C"][xh]
        if legbars.two_sided(lo) and common.two_sided(hi):
            return [leg(lo, +1, "front"), leg(front.by["C"][k], -2, "front"), leg(hi, +1, "front")]
    return None


def value(legs: list[dict]) -> float:
    return sum(100.0 * lg["qty"] * lg["last"] for lg in legs)


def remark(legs: list[dict], ons: dict, s: str) -> int:
    stale = 0
    for lg in legs:
        ch = ons[lg["where"]](s)
        q = ch.by["C"].get(lg["strike"]) if ch not in (None, NOT_FETCHED) else None
        if q is not None and common.two_sided(q):
            lg["last"], lg["q"] = _mid(q), dict(q)
        else:
            stale += 1
    return stale


def costs(symbol: str, legs: list[dict], quotes: str, closing: bool) -> float:
    n = sum(abs(lg["qty"]) for lg in legs)
    sells = sum(abs(lg["qty"]) for lg in legs if (lg["qty"] < 0) != closing)
    fee = (fees.ic_close_fee if closing else fees.ic_open_fee)(symbol, 1, legs=n, sell_legs=sells, ndigits=4)
    return fee + sum(fees.slippage_dollars([lg[quotes]], abs(lg["qty"]), {}, symbol=symbol) for lg in legs)


def walk(legs: list[dict], sessions: list[str], ons: dict, c: dict, debit: float) -> dict:
    """One walk of the marks, the session each exit leaves on: {exit: (session, why, value)}. Every exit
    takes a gain of `target` of the debit at a close; `t21` closes at the 21-day session, `stop` at a
    loss of `stop` of the debit, `both` at either; `hold` at the front expiry's session."""
    out: dict[str, tuple] = {}
    last = None
    for s in sessions:
        if s > c["last"]:
            break
        remark(legs, ons, s)
        v, last = value(legs), s
        gain = v - debit
        for e in EXITS:
            if e in out:
                continue
            if gain >= SPEC["target"] * debit:
                out[e] = (s, "target", v, [dict(lg) for lg in legs])
            elif e in ("stop", "both") and gain <= -SPEC["stop"] * debit:
                out[e] = (s, "stop", v, [dict(lg) for lg in legs])
            elif e in ("t21", "both") and s >= c["t21"]:
                out[e] = (s, "21 days", v, [dict(lg) for lg in legs])
            elif s == c["last"]:
                out[e] = (s, "expiry", v, [dict(lg) for lg in legs])
        if len(out) == len(EXITS):
            break
    for e in EXITS:
        if e not in out:
            out[e] = (last, "last stored session", value(legs), [dict(lg) for lg in legs])
    return out


def run_entry(c: dict, chains) -> dict:
    """Each shape's four exits on one entry. `chains(symbol, expiry)` → (sessions, chain_on)."""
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
        delta = sum(
            100.0 * lg["qty"] * ((f0 if lg["where"] == "front" else b0).delta(lg["q0"]) or 0.0) for lg in legs
        )
        exits = {}
        for e, (s, why_, v, held) in walk([dict(lg) for lg in legs], after, ons, c, debit).items():
            close_cost = costs(sym, held, "q", True) if why_ != "last stored session" else 0.0
            ch1 = f_on(s) if s else None
            exits[e] = {
                "gross": v - debit,
                "cost": open_cost + close_cost,
                "exit": s,
                "why": why_,
                "bp": debit,
                "delta": delta,
                "fwd0": f0.forward,
                "fwd1": (ch1.forward if ch1 not in (None, NOT_FETCHED) else None) or f0.forward,
                # The long leg's expiry carries the shape's vega: the back month, or the front for the fly.
                "iv0": atm_iv(f0 if shape == "butterfly" else b0),
                "iv1": atm_iv((f_on if shape == "butterfly" else b_on)(s)) if s else None,
                "days": max(calendars.days_between(c["entry"], s or c["entry"]), 1),
            }
        out[shape] = exits
    return out


def row(c: dict, a: dict, rate: float, mult: float = 1.0) -> dict:
    return {
        "date": c["entry"],
        "symbol": c["symbol"],
        "net": round(a["gross"] - mult * a["cost"], 2),
        "bp": round(a["bp"], 2),
        "days": a["days"],
        "rate": rate,
        "financed": checks.financed_delta(a["delta"], a["fwd0"], a["fwd1"], a["bp"], rate, a["days"]),
        "why": a["why"],
        "iv0": a.get("iv0"),
        "iv1": a.get("iv1"),
    }


def paired(rule_row: dict, hold_row: dict) -> dict:
    """The rule's trade less hold's on the same entry: the kit reads its net on the debit's capital."""
    return {
        "date": rule_row["date"],
        "symbol": rule_row["symbol"],
        "net": round(rule_row["net"] - hold_row["net"], 2),
        "bp": hold_row["bp"],
        "days": hold_row["days"],
        "rate": hold_row["rate"],
        "financed": 0.0,
        "why": f"{rule_row['why']} vs {hold_row['why']}",
    }


# ------------------------------------------------------------------------------------------------
# The plan and the study.


def pick_names() -> dict:
    from cherrypick.technicals import liquidity, skate

    lev = set(skate.leveraged_funds())
    tradable = sorted(
        {s for s, v in liquidity.load().items() if v.get("verdict") == liquidity.TRADABLE}
        | liquidity.reference_tradable()
    )
    names = [s for s in tradable if s not in lev and s.replace("/", ".") not in lev and not s.startswith("^")]
    return {
        "label": "the options-tradable list today: hindsight",
        "names": names,
        "left_out": sorted(set(tradable) - set(names)),
    }


def requests() -> list[dict]:
    uni = pick_names()
    doc = {**plan_entries(uni["names"], date.today()), "universe": uni}
    write_text_atomic(common.out_dir(143) / "plan.json", json.dumps(doc))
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
    arms: dict[str, list[dict]] = {a: [] for a in ARMS}
    absolute: dict[str, list[dict]] = {f"{s}@{e}": [] for s in SHAPES for e in EXITS}
    beside: dict[str, list[dict]] = {f"{a}@{s}": [] for a in ARMS for s, _ in STRESSES}
    coverage = {a: {"eligible": [], "skipped": []} for a in ARMS}
    why: Counter = Counter()
    exits: Counter = Counter()
    for c in entries:
        got = run_entry(c, chains)
        r = None
        for shape in SHAPES:
            g = got if "skip" in got else got[shape]
            if "rule_skip" in g:
                why[f"{shape}: {g['rule_skip']}"] += 1
                continue
            for rl in RULES:
                coverage[f"{shape}:{rl}"]["eligible"].append(c["entry"])
            if "skip" in g:
                why[f"{shape}: {g['skip']}"] += 1
                for rl in RULES:
                    coverage[f"{shape}:{rl}"]["skipped"].append(c["entry"])
                continue
            r = rate(c["entry"]) if r is None else r
            rows = {e: row(c, g[e], r) for e in EXITS}
            for e in EXITS:
                absolute[f"{shape}@{e}"].append(rows[e])
                exits[f"{shape}@{e}: {g[e]['why']}"] += 1
            for rl in RULES:
                arms[f"{shape}:{rl}"].append(paired(rows[rl], rows["hold"]))
                for s, mult in STRESSES:
                    beside[f"{shape}:{rl}@{s}"].append(
                        paired(row(c, g[rl], r, mult), row(c, g["hold"], r, mult))
                    )
        rep.advance("entries", key=c["symbol"], current=c["entry"])
    extra = {
        "coverage": coverage,
        "absolute": absolute,
        "beside_arms": beside,
        "skips": dict(why),
        "exits": dict(exits),
        "planned": len(doc["entries"]),
        "names": len(doc.get("universe", {}).get("names", [])),
    }
    return common.Fills(arms, extra=extra)


def report(rows: list[dict]) -> dict:
    return {
        "n": len(rows),
        "names": len({r.get("symbol") for r in rows}),
        "closed": dict(Counter(r.get("why", "") for r in rows)),
    }


def _reported_rule() -> dict:
    return {k: v for k, v in RULE.items() if k != "coverage"}


def name_split(block: dict, arms: dict[str, list[dict]]) -> dict:
    halves: dict[str, dict] = {}
    for a, rows in arms.items():
        parts = {
            i: [r for r in rows if core_robustness.name_half(r.get("symbol") or "") == i] for i in (0, 1)
        }
        got = kit_rule.evaluate(_reported_rule(), {f"half_{i}": p for i, p in parts.items()})
        halves[a] = {k: v["verdict"] for k, v in got["arms"].items()}
        arm = block["arms"].get(a)
        if arm and arm["verdict"] == "pass" and any(v != "pass" for v in halves[a].values()):
            arm["verdict"] = "fail"
            arm["why"] = "passed whole, not in both name halves: " + ", ".join(
                f"{k} {v}" for k, v in halves[a].items()
            )
            block["verdict"][a] = "fail"
    return halves


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict on each rule's paired difference from hold, the name-half check, and beside it
    the cost stresses, every shape and exit read on its own trades, skips and exits."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": 143, **block}
    doc["name_halves"] = name_split(block, arms)
    doc["verdict"], doc["arms"] = block["verdict"], block["arms"]
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side))
        doc["beside"] = {
            k: {x: y for x, y in v.items() if x in ("verdict", "why")} for k, v in own["arms"].items()
        }
    absolute = {k: v for k, v in (extra.get("absolute") or {}).items() if v}
    if absolute:
        own = study_run.with_reasons(kit_rule.evaluate(ABSOLUTE_RULE, absolute))
        doc["absolute"] = {
            k: {"verdict": v["verdict"], "why": v["why"], **report(absolute[k])}
            for k, v in own["arms"].items()
        }
        doc["iv"] = {k: iv_report(rows) for k, rows in absolute.items()}
    for k in ("skips", "exits", "planned", "names"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 143, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
