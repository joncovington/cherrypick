"""Item 142: a monthly short strangle on liquid names against the same shorts with wings.

The declaration is research/items/item142.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: the names (the options-tradable list today, leveraged, inverse and volatility funds left out:
  hindsight), each standard monthly from 2020 whose 21-day session has passed, its entry (the first
  trading session 45 calendar days or fewer before it) and its 21-day close. Writes the frozen entries
  (`plan.json`) and one chain request per name and monthly, entry through close.
- `study`: each entry's strangle (a put and a call nearest 16 delta) and the same shorts with wings
  (the widest listed equal width at which the condor risks $350 or less), marked at each close's mid,
  taken at half the credit before the 21-day session or closed there. Two arms on the same entries,
  each judged by the declared RULE; a pass must also hold in both name halves.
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

#: The kit's three bars on each arm's trades. One run from 2020, no split: every trade is read once.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 142},
    "delta": True,
    "splits": [],
    # More than this share of an arm's eligible entries unpriced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

#: The trade, declared (research/items/item142.md states each in words).
SPEC = {
    "first_entry": "2020-01-02",
    "entry_days": 45,
    "close_days": 21,
    "short_delta": 0.16,
    "take_profit": 0.5,
    "condor_max_risk": 350.0,
    "reg_t": {"rate": 0.20, "floor": 0.10},
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    "cost_stress": 1.5,
    "cost_reported": 2.0,
}
ARMS = ("strangle", "condor")
NOT_FETCHED = "not fetched"

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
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
    """The first trading session on or after `d`."""
    while not cal.is_trading_day(d):
        d += timedelta(days=1)
    return d.isoformat()


def schedule(expiry: str) -> dict:
    """A monthly's entry (45 days or fewer before it) and its 21-day close."""
    e = date.fromisoformat(expiry)
    return {
        "expiry": expiry,
        "entry": on_or_after(e - timedelta(days=SPEC["entry_days"])),
        "close": on_or_after(e - timedelta(days=SPEC["close_days"])),
    }


def plan_entries(names: list[str], today: date) -> dict:
    """Every name's monthly entries from `first_entry` whose 21-day close is before `today`."""
    first = date.fromisoformat(SPEC["first_entry"])
    cycles = []
    for e in calendars.monthlies_between(first, today + timedelta(days=60)):
        c = schedule(e.isoformat())
        if c["entry"] >= SPEC["first_entry"] and c["close"] < today.isoformat():
            cycles.append(c)
    entries = [{"symbol": s, **c} for s in names for c in cycles]
    reqs = [
        {"symbol": c["symbol"], "expiration": c["expiry"], "start": c["entry"], "through": c["close"]}
        for c in entries
    ]
    return {"spec": SPEC, "entries": entries, "requests": reqs}


# ------------------------------------------------------------------------------------------------
# Pure: legs and positions.


def _mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


def meets_floor(chain) -> bool:
    """`storequality`'s floor on one chain: 60% of its quotes two-sided and 15 strikes a side."""
    f = SPEC["floor"]
    qs = [q for side in chain.by.values() for q in side.values()]
    if not qs:
        return False
    two = sum(1 for q in qs if legbars.two_sided(q)) / len(qs)
    return two >= f["min_two_sided"] and min(len(chain.by["C"]), len(chain.by["P"])) >= f["min_strikes"]


def leg(q: dict, qty: int) -> dict:
    return {
        "right": q["right"],
        "strike": q["strike"],
        "qty": qty,
        "q0": dict(q),
        "q": dict(q),
        "last": _mid(q),
    }


def value(legs: list[dict]) -> float:
    """The position's value at its legs' last mids, dollars (negative for a net short)."""
    return sum(100.0 * lg["qty"] * lg["last"] for lg in legs)


def position_delta(chain, legs: list[dict]) -> float:
    return sum(100.0 * lg["qty"] * (chain.delta(lg["q0"]) or 0.0) for lg in legs)


def reg_t(forward: float, put: dict, call: dict) -> float:
    """A short strangle's Reg T requirement: the larger side's (20% of the underlying less the amount
    out of the money, at least 10% of the strike, plus its premium) plus the other side's premium."""
    r, fl = SPEC["reg_t"]["rate"], SPEC["reg_t"]["floor"]
    p_req = 100.0 * (max(r * forward - max(0.0, forward - put["strike"]), fl * put["strike"]) + _mid(put))
    c_req = 100.0 * (max(r * forward - max(0.0, call["strike"] - forward), fl * call["strike"]) + _mid(call))
    return max(p_req, c_req) + 100.0 * (_mid(call) if p_req >= c_req else _mid(put))


def wings(chain, put: dict, call: dict) -> tuple[dict, dict, float] | None:
    """The widest equal width, listed on both sides and quoted (a zero bid allowed), at which the condor
    risks `condor_max_risk` or less at mid: (long put, long call, width), or None."""
    best = None
    widths = sorted({round(put["strike"] - k, 4) for k in chain.by["P"] if k < put["strike"]})
    for w in widths:
        lp, lc = (
            chain.by["P"].get(round(put["strike"] - w, 4)),
            chain.by["C"].get(round(call["strike"] + w, 4)),
        )
        if lp is None or lc is None or not common.two_sided(lp) or not common.two_sided(lc):
            continue
        credit = _mid(put) + _mid(call) - _mid(lp) - _mid(lc)
        if 100.0 * (w - credit) <= SPEC["condor_max_risk"]:
            best = (lp, lc, w)
    return best


def open_entry(chain) -> dict:
    """The strangle's shorts on one chain, or {"skip": why} (unpriced)."""
    if chain is None:
        return {"skip": "no chain"}
    if chain is NOT_FETCHED:
        return {"skip": NOT_FETCHED}
    if not meets_floor(chain):
        return {"skip": "below floor"}
    if chain.forward is None:
        return {"skip": "no forward"}
    p, c = chain.nearest("P", SPEC["short_delta"]), chain.nearest("C", SPEC["short_delta"])
    if p is None or c is None or not legbars.two_sided(p) or not legbars.two_sided(c):
        return {"skip": "no shorts"}
    return {"put": p, "call": c}


def remark(legs: list[dict], chain) -> int:
    """Each leg's last mid from `chain`; an unquoted leg keeps its last. How many kept their last."""
    stale = 0
    for lg in legs:
        q = chain.by[lg["right"]].get(lg["strike"]) if chain not in (None, NOT_FETCHED) else None
        if q is not None and common.two_sided(q):
            lg["last"], lg["q"] = _mid(q), dict(q)
        else:
            stale += 1
    return stale


def costs(symbol: str, legs: list[dict], quotes: str, closing: bool) -> float:
    """Fees and the suite's slippage model on opening ("q0") or closing ("q") `legs`."""
    sells = sum(1 for lg in legs if (lg["qty"] < 0) != closing)
    fee = (fees.ic_close_fee if closing else fees.ic_open_fee)(
        symbol, 1, legs=len(legs), sell_legs=sells, ndigits=4
    )
    return fee + fees.slippage_dollars([lg[quotes] for lg in legs], 1, {}, symbol=symbol)


def hold(legs: list[dict], sessions: list[str], chain_on, close: str, credit: float) -> dict:
    """Mark at each close after the entry: taken at half the credit before `close`, else closed there."""
    stale, last = 0, None
    for s in sessions:
        if s > close:
            break
        last = s
        stale += remark(legs, chain_on(s)) > 0
        if s < close and -value(legs) <= (1.0 - SPEC["take_profit"]) * credit:
            return {"exit": s, "why": "take profit", "stale": stale}
        if s == close:
            return {"exit": s, "why": "21 days", "stale": stale}
    return {"exit": last, "why": "last stored session", "stale": stale}


def run_arm(
    symbol: str, legs: list[dict], after, chain_on, close: str, bp: float, delta: float, fwd0: float
) -> dict:
    """One arm held to its exit: net after costs (a position open at the last stored session is marked
    there and pays no close), the costs apart so a stress can scale them."""
    credit = -value(legs)
    open_cost = costs(symbol, legs, "q0", False)
    h = hold(legs, after, chain_on, close, credit)
    close_cost = costs(symbol, legs, "q", True) if h["why"] != "last stored session" else 0.0
    ch1 = chain_on(h["exit"]) if h["exit"] else None
    fwd1 = ch1.forward if ch1 not in (None, NOT_FETCHED) and ch1.forward else fwd0
    return {
        "gross": value(legs) + credit,
        "cost": open_cost + close_cost,
        "exit": h["exit"],
        "why": h["why"],
        "stale": h["stale"],
        "bp": bp,
        "delta": delta,
        "fwd0": fwd0,
        "fwd1": fwd1,
    }


def run_entry(c: dict, chains) -> dict:
    """Both arms of one entry. `chains(symbol, expiry)` → (sessions, chain_on)."""
    sessions, chain_on = chains(c["symbol"], c["expiry"])
    ch0 = chain_on(c["entry"])
    got = open_entry(ch0)
    if "skip" in got:
        return got
    p, k = got["put"], got["call"]
    after = [s for s in sessions if s > c["entry"]]
    fwd0 = ch0.forward
    out: dict[str, dict] = {}
    s_legs = [leg(p, -1), leg(k, -1)]
    out["strangle"] = run_arm(
        c["symbol"], s_legs, after, chain_on, c["close"], reg_t(fwd0, p, k), position_delta(ch0, s_legs), fwd0
    )
    w = wings(ch0, p, k)
    if w is None:
        out["condor"] = {"rule_skip": "no width within the condor's risk"}
    else:
        lp, lc, width = w
        c_legs = [leg(p, -1), leg(lp, +1), leg(k, -1), leg(lc, +1)]
        risk = max(100.0 * width + value(c_legs), 1.0)
        out["condor"] = run_arm(
            c["symbol"], c_legs, after, chain_on, c["close"], risk, position_delta(ch0, c_legs), fwd0
        )
    for a in ARMS:
        if "exit" in out[a]:
            out[a]["days"] = max(calendars.days_between(c["entry"], out[a]["exit"] or c["entry"]), 1)
    return out


def row(c: dict, a: dict, rate: float, mult: float = 1.0) -> dict:
    """One arm's trade as the kit reads it; `mult` scales its costs (the stresses)."""
    return {
        "date": c["entry"],
        "symbol": c["symbol"],
        "net": round(a["gross"] - mult * a["cost"], 2),
        "bp": round(a["bp"], 2),
        "days": a["days"],
        "rate": rate,
        "financed": checks.financed_delta(a["delta"], a["fwd0"], a["fwd1"], a["bp"], rate, a["days"]),
        "why": a["why"],
    }


# ------------------------------------------------------------------------------------------------
# The plan and the study.


def pick_names() -> dict:
    """The options-tradable list today (hindsight), leveraged, inverse and volatility funds left out."""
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
    """One chain request per name and monthly, entry through its 21-day close. Writes `plan.json`."""
    uni = pick_names()
    doc = {**plan_entries(uni["names"], date.today()), "universe": uni}
    write_text_atomic(common.out_dir(142) / "plan.json", json.dumps(doc))
    return doc["requests"]


def trading_days(start: str, through: str) -> list[str]:
    d, end, out = date.fromisoformat(start), date.fromisoformat(through), []
    while d <= end:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def chain_reader(inputs, conn, tick=None):
    """`chains(symbol, expiry)` → (sessions, chain_on), each session's chain read by key once and kept."""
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
    """Every entry's two arms. Reports overall and per symbol as it goes (one count per entry)."""
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {(s, e) for s, e, _, _ in inputs.keys}
    entries = [c for c in doc["entries"] if (c["symbol"], c["expiry"]) in declared]
    rate = common.rate_reader(10)
    chains = chain_reader(inputs, conn, lambda s: rep.at("entries", s))
    rep.split("entries", [c["symbol"] for c in entries], unit="entries")
    arms: dict[str, list[dict]] = {a: [] for a in ARMS}
    beside: dict[str, list[dict]] = {f"{a}@{s}": [] for a in ARMS for s, _ in STRESSES}
    coverage = {a: {"eligible": [], "skipped": []} for a in ARMS}
    why: Counter = Counter()
    exits: Counter = Counter()
    stale = 0
    for c in entries:
        got = run_entry(c, chains)
        if "skip" in got:
            why[got["skip"]] += 1
            for a in ARMS:
                coverage[a]["eligible"].append(c["entry"])
                coverage[a]["skipped"].append(c["entry"])
        else:
            r = rate(c["entry"])
            for a in ARMS:
                if "rule_skip" in got[a]:
                    why[f"{a}: {got[a]['rule_skip']}"] += 1
                    continue
                coverage[a]["eligible"].append(c["entry"])
                arms[a].append(row(c, got[a], r))
                for s, mult in STRESSES:
                    beside[f"{a}@{s}"].append(row(c, got[a], r, mult))
                exits[f"{a}: {got[a]['why']}"] += 1
                stale += got[a].get("stale", 0)
        rep.advance("entries", key=c["symbol"], current=c["entry"])
    extra = {
        "coverage": coverage,
        "beside_arms": beside,
        "skips": dict(why),
        "exits": dict(exits),
        "stale_marks": stale,
        "planned": len(doc["entries"]),
        "names": len(doc.get("universe", {}).get("names", [])),
    }
    return common.Fills(arms, extra=extra)


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one arm: its trades, how they closed, its names."""
    return {
        "n": len(rows),
        "names": len({r.get("symbol") for r in rows}),
        "closed": dict(Counter(r.get("why", "") for r in rows)),
    }


def _reported_rule() -> dict:
    return {k: v for k, v in RULE.items() if k != "coverage"}


def name_split(block: dict, arms: dict[str, list[dict]]) -> dict:
    """B9: each arm's verdict on each name half; an arm that passes whole and fails a half is a fail."""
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
    """The kit's verdict block by RULE with each arm's `why`, the name-half check, and beside it the cost
    stresses, why entries were skipped, how trades closed, and the condor less the strangle on the same
    entries."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": 142, **block}
    doc["name_halves"] = name_split(block, arms)
    doc["verdict"] = block["verdict"]
    doc["arms"] = block["arms"]
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side))
        doc["beside"] = {
            k: {x: y for x, y in v.items() if x in ("verdict", "why", "parts")}
            for k, v in own["arms"].items()
        }
    s = {(r["symbol"], r["date"]): r for r in arms.get("strangle", [])}
    paired = [
        r["net"] / r["bp"] - s[(r["symbol"], r["date"])]["net"] / s[(r["symbol"], r["date"])]["bp"]
        for r in arms.get("condor", [])
        if (r.get("symbol"), r["date"]) in s and r["bp"] and s[(r["symbol"], r["date"])]["bp"]
    ]
    doc["condor_less_strangle_return_on_risk"] = {
        "n": len(paired),
        "mean": round(sum(paired) / len(paired), 4) if paired else None,
        "mde": core_robustness.planned_mde(paired, len(paired)) if len(paired) > 1 else None,
    }
    for k in ("skips", "exits", "stale_marks", "planned", "names"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`)."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 142, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
