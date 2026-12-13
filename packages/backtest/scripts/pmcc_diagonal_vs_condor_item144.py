"""Item 144: a PMCC-style call diagonal on liquid names, monthly, against a 16-delta iron condor.

The declaration is research/items/item144.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: the names (the options-tradable list today, leveraged, inverse and volatility funds left out:
  hindsight) and each standard monthly cycle from 2020: the diagonal's entry 30 days or fewer before
  the front monthly, its roll the session before that monthly, its close the session before the next;
  the condor's entry 45 days or fewer before the front monthly and its 21-day close. One chain request
  per name, expiry and window.
- `study`: the diagonal (long the call nearest 70 delta two monthlies past the front, short the call
  nearest 30 delta on the front, rolled once to the next monthly's 30-delta call, closed the session
  before that monthly) and the condor (16-delta shorts, the widest equal wings within $350 of risk,
  half its credit or 21 days). Each judged by the declared RULE on its own trades; a pass must also
  hold in both name halves.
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
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 144},
    "delta": True,
    "splits": [],
    "coverage": {"max_skipped_share": 0.10},
}

#: The trades, declared (research/items/item144.md states each in words).
SPEC = {
    "first_entry": "2020-01-02",
    "diagonal_entry_days": 30,
    "long_delta": 0.70,
    "short_delta": 0.30,
    # The OTM diagonals (owner's calls 2026-12-13, before any read): long the next monthly's call, short
    # the front's, closed the session before the front expiry, no roll; each leg inside its band and the
    # entry debit at most 75% of the strikes' width. Two arms: 35/15 and 40/10.
    "otm": {
        "otm_35_15": {"long_delta": 0.35, "short_delta": 0.15},
        "otm_40_10": {"long_delta": 0.40, "short_delta": 0.10},
        "long_band": [0.30, 0.40],
        "short_band": [0.10, 0.20],
        "max_debit_of_width": 0.75,
    },
    "condor_entry_days": 45,
    "condor_close_days": 21,
    "condor_short_delta": 0.16,
    "condor_take_profit": 0.5,
    "condor_max_risk": 350.0,
    "account_debit": 350.0,
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    "cost_stress": 1.5,
    "cost_reported": 2.0,
}
ARMS = ("diagonal", "otm_35_15", "otm_40_10", "condor")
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
    """The last trading session before `expiry`."""
    d = date.fromisoformat(expiry) - timedelta(days=1)
    while not cal.is_trading_day(d):
        d -= timedelta(days=1)
    return d.isoformat()


def cycles(today: date) -> list[dict]:
    """Each monthly cycle from `first_entry` whose diagonal closes before `today`: the front, next and
    long monthlies, the diagonal's entry, roll and close, and the condor's entry and close."""
    first = date.fromisoformat(SPEC["first_entry"])
    ms = [e.isoformat() for e in calendars.monthlies_between(first, today + timedelta(days=200))]
    out = []
    for i in range(len(ms) - 2):
        e1, e2, e3 = ms[i], ms[i + 1], ms[i + 2]
        f = date.fromisoformat(e1)
        c = {
            "front": e1,
            "next": e2,
            "long": e3,
            "entry": on_or_after(f - timedelta(days=SPEC["diagonal_entry_days"])),
            "roll": before(e1),
            "close": before(e2),
            "condor_entry": on_or_after(f - timedelta(days=SPEC["condor_entry_days"])),
            "condor_close": on_or_after(f - timedelta(days=SPEC["condor_close_days"])),
        }
        if c["condor_entry"] >= SPEC["first_entry"] and c["close"] < today.isoformat():
            out.append(c)
    return out


def plan_entries(names: list[str], today: date) -> dict:
    cs = cycles(today)
    entries = [{"symbol": s, **c} for s in names for c in cs]
    reqs = []
    for c in entries:
        s = c["symbol"]
        reqs += [
            {"symbol": s, "expiration": c["front"], "start": c["entry"], "through": c["roll"]},
            {"symbol": s, "expiration": c["next"], "start": c["roll"], "through": c["close"]},
            {"symbol": s, "expiration": c["next"], "start": c["entry"], "through": c["roll"]},
            {"symbol": s, "expiration": c["long"], "start": c["entry"], "through": c["close"]},
            {"symbol": s, "expiration": c["front"], "start": c["condor_entry"], "through": c["condor_close"]},
        ]
    return {"spec": SPEC, "entries": entries, "requests": reqs}


# ------------------------------------------------------------------------------------------------
# Pure: legs.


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
    """Why `chain` cannot be traded on, or None."""
    if chain is None:
        return "no chain"
    if chain is NOT_FETCHED:
        return NOT_FETCHED
    if not meets_floor(chain):
        return "below floor"
    if chain.forward is None:
        return "no forward"
    return None


def call_at_delta(chain, target: float) -> dict | None:
    """The two-sided call, in or out of the money, whose delta is nearest `target`; the higher strike on
    a tie."""
    best = None
    for k in sorted(chain.by["C"], reverse=True):
        q = chain.by["C"][k]
        if not legbars.two_sided(q):
            continue
        d = chain.delta(q)
        if d is None:
            continue
        if best is None or abs(d - target) < best[0]:
            best = (abs(d - target), q)
    return None if best is None else best[1]


def leg(q: dict, qty: int, expiry: str) -> dict:
    return {
        "right": q["right"],
        "strike": q["strike"],
        "qty": qty,
        "expiry": expiry,
        "q0": dict(q),
        "q": dict(q),
        "last": _mid(q),
    }


def value(legs: list[dict]) -> float:
    return sum(100.0 * lg["qty"] * lg["last"] for lg in legs)


def remark(lg: dict, chain) -> bool:
    """Move one leg to `chain`'s mid; False (kept its last) when unquoted."""
    q = chain.by[lg["right"]].get(lg["strike"]) if chain not in (None, NOT_FETCHED) else None
    if q is not None and common.two_sided(q):
        lg["last"], lg["q"] = _mid(q), dict(q)
        return True
    return False


def costs(symbol: str, legs: list[dict], quotes: str, closing: bool) -> float:
    if not legs:
        return 0.0
    sells = sum(1 for lg in legs if (lg["qty"] < 0) != closing)
    fee = (fees.ic_close_fee if closing else fees.ic_open_fee)(
        symbol, 1, legs=len(legs), sell_legs=sells, ndigits=4
    )
    return fee + fees.slippage_dollars([lg[quotes] for lg in legs], 1, {}, symbol=symbol)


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
# Pure: the diagonal.


def run_diagonal(c: dict, chains) -> dict:
    """Open, roll once, close. `chains(symbol, expiry)` → (sessions, chain_on)."""
    sym = c["symbol"]
    _, front_on = chains(sym, c["front"])
    _, next_on = chains(sym, c["next"])
    long_sessions, long_on = chains(sym, c["long"])
    f0, l0 = front_on(c["entry"]), long_on(c["entry"])
    why = usable(f0) or usable(l0)
    if why:
        return {"skip": why}
    lq, sq = call_at_delta(l0, SPEC["long_delta"]), f0.nearest("C", SPEC["short_delta"])
    if lq is None or sq is None or not legbars.two_sided(sq):
        return {"skip": "no legs"}
    long_leg, short = leg(lq, +1, c["long"]), leg(sq, -1, c["front"])
    debit = value([long_leg, short])
    if debit <= 0:
        return {"rule_skip": "no debit"}
    delta = 100.0 * ((l0.delta(lq) or 0.0) - (f0.delta(sq) or 0.0))
    cost = costs(sym, [long_leg, short], "q0", False)
    cash = -debit
    stale = 0
    # The roll: buy the short back the session before the front monthly; sell the next's 30-delta call.
    fr = front_on(c["roll"])
    stale += not remark(short, fr)
    cash += -100.0 * short["last"]
    cost += costs(sym, [short], "q", True)
    n_on = next_on(c["roll"])
    rolled = None
    if usable(n_on) is None:
        nq = n_on.nearest("C", SPEC["short_delta"])
        if nq is not None and legbars.two_sided(nq):
            rolled = leg(nq, -1, c["next"])
            cash += 100.0 * rolled["last"]
            cost += costs(sym, [rolled], "q0", False)
    # The close: the session before the next monthly.
    stale += not remark(long_leg, long_on(c["close"]))
    out_legs = [long_leg]
    if rolled is not None:
        stale += not remark(rolled, next_on(c["close"]))
        out_legs.append(rolled)
    cash += value(out_legs)
    cost += costs(sym, out_legs, "q", True)
    fwd1 = (
        long_on(c["close"]).forward if long_on(c["close"]) not in (None, NOT_FETCHED) else None
    ) or l0.forward
    return {
        "gross": cash,
        "cost": cost,
        "bp": debit,
        "delta": delta,
        "fwd0": l0.forward,
        "fwd1": fwd1,
        "iv0": atm_iv(l0),
        "iv1": atm_iv(long_on(c["close"])),
        "exit": c["close"],
        "why": "rolled, closed" if rolled is not None else "roll refused, closed",
        "stale": stale,
        "days": max(calendars.days_between(c["entry"], c["close"]), 1),
        "date": c["entry"],
        "long_strike": lq["strike"],
        "short_strike": sq["strike"],
    }


def run_otm(c: dict, chains, arm: str) -> dict:
    """An OTM diagonal: long the next monthly's call nearest the arm's long delta, short the front's
    nearest its short delta, both inside their bands, the debit at most 75% of the width; closed the
    session before the front expiry."""
    o = SPEC["otm"]
    sym = c["symbol"]
    _, front_on = chains(sym, c["front"])
    _, next_on = chains(sym, c["next"])
    f0, n0 = front_on(c["entry"]), next_on(c["entry"])
    why = usable(f0) or usable(n0)
    if why:
        return {"skip": why}
    lq, sq = call_at_delta(n0, o[arm]["long_delta"]), f0.nearest("C", o[arm]["short_delta"])
    if lq is None or sq is None or not legbars.two_sided(sq):
        return {"skip": "no legs"}
    ld, sd = n0.delta(lq) or 0.0, f0.delta(sq) or 0.0
    if not (o["long_band"][0] <= ld <= o["long_band"][1] and o["short_band"][0] <= sd <= o["short_band"][1]):
        return {"rule_skip": "a leg outside its delta band"}
    width = sq["strike"] - lq["strike"]
    if width <= 0:
        return {"rule_skip": "short strike not above the long"}
    long_leg, short = leg(lq, +1, c["next"]), leg(sq, -1, c["front"])
    debit = value([long_leg, short])
    if debit <= 0:
        return {"rule_skip": "no debit"}
    if debit > o["max_debit_of_width"] * 100.0 * width:
        return {"rule_skip": "debit over 75% of the width"}
    cost = costs(sym, [long_leg, short], "q0", False)
    stale = (not remark(short, front_on(c["roll"]))) + (not remark(long_leg, next_on(c["roll"])))
    cost += costs(sym, [long_leg, short], "q", True)
    n1 = next_on(c["roll"])
    return {
        "gross": value([long_leg, short]) - debit,
        "cost": cost,
        "bp": debit,
        "delta": 100.0 * (ld - sd),
        "fwd0": n0.forward,
        "fwd1": (n1.forward if n1 not in (None, NOT_FETCHED) else None) or n0.forward,
        "iv0": atm_iv(n0),
        "iv1": atm_iv(n1),
        "exit": c["roll"],
        "why": "closed before the front expiry",
        "stale": stale,
        "days": max(calendars.days_between(c["entry"], c["roll"]), 1),
        "date": c["entry"],
        "long_strike": lq["strike"],
        "short_strike": sq["strike"],
        "width": width,
    }


# ------------------------------------------------------------------------------------------------
# Pure: the condor (item 142's condor, on the front monthly).


def wings(chain, put: dict, call: dict):
    best = None
    widths = sorted({round(put["strike"] - k, 4) for k in chain.by["P"] if k < put["strike"]})
    for w in widths:
        lp, lc = (
            chain.by["P"].get(round(put["strike"] - w, 4)),
            chain.by["C"].get(round(call["strike"] + w, 4)),
        )
        if lp is None or lc is None or not common.two_sided(lp) or not common.two_sided(lc):
            continue
        if 100.0 * (w - (_mid(put) + _mid(call) - _mid(lp) - _mid(lc))) <= SPEC["condor_max_risk"]:
            best = (lp, lc, w)
    return best


def run_condor(c: dict, chains) -> dict:
    sym = c["symbol"]
    sessions, on = chains(sym, c["front"])
    ch0 = on(c["condor_entry"])
    why = usable(ch0)
    if why:
        return {"skip": why}
    p, k = ch0.nearest("P", SPEC["condor_short_delta"]), ch0.nearest("C", SPEC["condor_short_delta"])
    if p is None or k is None or not legbars.two_sided(p) or not legbars.two_sided(k):
        return {"skip": "no shorts"}
    w = wings(ch0, p, k)
    if w is None:
        return {"rule_skip": "no width within the condor's risk"}
    lp, lc, width = w
    legs = [leg(p, -1, c["front"]), leg(lp, +1, c["front"]), leg(k, -1, c["front"]), leg(lc, +1, c["front"])]
    credit = -value(legs)
    cost = costs(sym, legs, "q0", False)
    delta = sum(100.0 * lg["qty"] * (ch0.delta(lg["q0"]) or 0.0) for lg in legs)
    stale, exit_, why = 0, None, "last stored session"
    for s in sessions:
        if s <= c["condor_entry"] or s > c["condor_close"]:
            continue
        exit_ = s
        stale += sum(not remark(lg, on(s)) for lg in legs) > 0
        if s < c["condor_close"] and -value(legs) <= (1.0 - SPEC["condor_take_profit"]) * credit:
            why = "take profit"
            break
        if s == c["condor_close"]:
            why = "21 days"
            break
    if why != "last stored session":
        cost += costs(sym, legs, "q", True)
    ch1 = on(exit_) if exit_ else None
    return {
        "gross": value(legs) + credit,
        "cost": cost,
        "bp": max(100.0 * width - credit, 1.0),
        "delta": delta,
        "fwd0": ch0.forward,
        "fwd1": (ch1.forward if ch1 not in (None, NOT_FETCHED) else None) or ch0.forward,
        "iv0": atm_iv(ch0),
        "iv1": atm_iv(ch1),
        "exit": exit_,
        "why": why,
        "stale": stale,
        "days": max(calendars.days_between(c["condor_entry"], exit_ or c["condor_entry"]), 1),
        "date": c["condor_entry"],
    }


def row(c: dict, a: dict, rate: float, mult: float = 1.0) -> dict:
    return {
        "date": a["date"],
        "symbol": c["symbol"],
        "cycle": c["front"],
        "net": round(a["gross"] - mult * a["cost"], 2),
        "bp": round(a["bp"], 2),
        "days": a["days"],
        "rate": rate,
        "financed": checks.financed_delta(a["delta"], a["fwd0"], a["fwd1"], a["bp"], rate, a["days"]),
        "why": a["why"],
        "iv0": a.get("iv0"),
        "iv1": a.get("iv1"),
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
    write_text_atomic(common.out_dir(144) / "plan.json", json.dumps(doc))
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
RUNNERS = {
    "diagonal": run_diagonal,
    "otm_35_15": lambda c, ch: run_otm(c, ch, "otm_35_15"),
    "otm_40_10": lambda c, ch: run_otm(c, ch, "otm_40_10"),
    "condor": run_condor,
}


def trades(inputs, conn, rep: core_progress.Reporter) -> common.Fills:
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {(s, e) for s, e, _, _ in inputs.keys}
    entries = [
        c for c in doc["entries"]
        if all((c["symbol"], e) in declared for e in (c["front"], c["next"], c["long"]))
    ]  # fmt: skip
    rate = common.rate_reader(10)
    chains = chain_reader(inputs, conn, lambda s: rep.at("cycles", s))
    rep.split("cycles", [c["symbol"] for c in entries], unit="cycles")
    arms: dict[str, list[dict]] = {a: [] for a in ARMS}
    beside: dict[str, list[dict]] = {f"{a}@{s}": [] for a in ARMS for s, _ in STRESSES}
    coverage = {a: {"eligible": [], "skipped": []} for a in ARMS}
    why: Counter = Counter()
    exits: Counter = Counter()
    stale = 0
    for c in entries:
        for a in ARMS:
            got = RUNNERS[a](c, chains)
            if "rule_skip" in got:
                why[f"{a}: {got['rule_skip']}"] += 1
                continue
            day = c["condor_entry"] if a == "condor" else c["entry"]
            coverage[a]["eligible"].append(day)
            if "skip" in got:
                coverage[a]["skipped"].append(day)
                why[f"{a}: {got['skip']}"] += 1
                continue
            r = rate(day)
            arms[a].append(row(c, got, r))
            for s, mult in STRESSES:
                beside[f"{a}@{s}"].append(row(c, got, r, mult))
            exits[f"{a}: {got['why']}"] += 1
            stale += got["stale"]
        rep.advance("cycles", key=c["symbol"], current=c["entry"])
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
    return {
        "n": len(rows),
        "names": len({r.get("symbol") for r in rows}),
        "closed": dict(Counter(r.get("why", "") for r in rows)),
        "return_on_risk": round(sum(r["net"] for r in rows) / sum(r["bp"] for r in rows), 4)
        if rows
        else None,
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
    """The kit's verdict block by RULE, the name-half check, and beside it the cost stresses, skips,
    exits, the diagonal less the condor on return on risk in the same cycles, and the diagonal's trades
    whose debit fits the account's $350."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": 144, **block}
    doc["name_halves"] = name_split(block, arms)
    doc["verdict"], doc["arms"] = block["verdict"], block["arms"]
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side))
        doc["beside"] = {
            k: {x: y for x, y in v.items() if x in ("verdict", "why", "parts")}
            for k, v in own["arms"].items()
        }
    cond = {(r.get("symbol"), r.get("cycle")): r for r in arms.get("condor", [])}
    paired = [
        r["net"] / r["bp"]
        - cond[(r.get("symbol"), r.get("cycle"))]["net"] / cond[(r.get("symbol"), r.get("cycle"))]["bp"]
        for r in arms.get("diagonal", [])
        if (r.get("symbol"), r.get("cycle")) in cond and r["bp"]
    ]
    doc["diagonal_less_condor_return_on_risk"] = {
        "n": len(paired),
        "mean": round(sum(paired) / len(paired), 4) if paired else None,
        "mde": core_robustness.planned_mde(paired, len(paired)) if len(paired) > 1 else None,
    }
    small = [r for r in arms.get("diagonal", []) if r["bp"] <= SPEC["account_debit"]]
    doc["diagonal_within_account_debit"] = report(small)
    doc["iv"] = {a: iv_report(rows) for a, rows in arms.items() if rows}
    for k in ("skips", "exits", "stale_marks", "planned", "names"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 144, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
