"""Item 145: item 142's monthly condor on liquid names, with and without a decision-point roll.

The declaration is research/items/item145.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: the names (the options-tradable list today, leveraged, inverse and volatility funds left out:
  hindsight), each standard monthly from 2020 whose 21-day session has passed, its entry (the first
  trading session 45 calendar days or fewer before it) and its 21-day close. Writes the frozen entries
  (`plan.json`) and one chain request per name and monthly, entry through close.
- `study`: each entry's condor (16-delta shorts, the widest equal wings within $350 of risk), taken at
  half its net credit before the 21-day session or closed there. `condor` never adjusts. `roll` sets a
  decision point halfway from the entry forward to each short strike; the first close past one rolls
  that side's vertical out to the 16-delta strike further from the money, same width and expiry, once a
  side, and never moves the other side. Both arms judged by the declared RULE; the roll passes only if
  it also beats the condor on return on risk, paired by entry, and holds in both name halves. Reported
  beside: each arm and the paired difference by entry IV third and by whether IV rose or fell.
"""

from __future__ import annotations

import json
import math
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
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 145},
    "delta": True,
    "splits": [],
    # More than this share of an arm's eligible entries unpriced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

#: The trade, declared (research/items/item145.md states each in words).
SPEC = {
    "first_entry": "2020-01-02",
    "entry_days": 45,
    "close_days": 21,
    "short_delta": 0.16,
    "take_profit": 0.5,
    "condor_max_risk": 350.0,
    "decision_point": 0.5,
    # The roll's own bar beside RULE: its return on risk less the condor's, paired by entry, mean above
    # zero at this t over at least RULE's min_n entries.
    "paired_t_bar": 2.0,
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    "cost_stress": 1.5,
    "cost_reported": 2.0,
}
ARMS = ("condor", "roll")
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


def atm_iv(chain) -> float | None:
    """The chain's at-the-money implied volatility: the two-sided call nearest the forward's."""
    if chain in (None, NOT_FETCHED) or not chain.forward:
        return None
    ks = [k for k, q in chain.by["C"].items() if legbars.two_sided(q)]
    if not ks:
        return None
    return chain.iv(chain.by["C"][min(ks, key=lambda k: (abs(k - chain.forward), k))])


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
    """The condor's four legs on one chain, {"skip": why} (unpriced) or {"rule_skip": why}."""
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
    w = wings(chain, p, c)
    if w is None:
        return {"rule_skip": "no width within the condor's risk"}
    lp, lc, width = w
    return {"put": p, "call": c, "long_put": lp, "long_call": lc, "width": width}


def decision_points(forward: float, put_strike: float, call_strike: float) -> dict:
    """The alert on each side: `decision_point` of the way from the entry forward to its short strike."""
    f = SPEC["decision_point"]
    return {"P": forward - f * (forward - put_strike), "C": forward + f * (call_strike - forward)}


def tested(forward: float, points: dict, done: set) -> str | None:
    """The side whose decision point the close has reached and that has not rolled yet, or None."""
    if "P" not in done and forward <= points["P"]:
        return "P"
    if "C" not in done and forward >= points["C"]:
        return "C"
    return None


def roll_legs(chain, legs: list[dict], right: str, width: float) -> list[dict] | None:
    """The new vertical on `right`: the short whose |delta| is nearest 16, strictly further from the
    money than today's short, its long `width` further out, both two-sided. None if there is none."""
    short = next(lg for lg in legs if lg["right"] == right and lg["qty"] < 0)
    s = chain.nearest(right, SPEC["short_delta"], beyond=short["strike"])
    if s is None or not legbars.two_sided(s):
        return None
    k = round(s["strike"] - width if right == "P" else s["strike"] + width, 4)
    lng = chain.by[right].get(k)
    if lng is None or not common.two_sided(lng):
        return None
    return [leg(s, -1), leg(lng, +1)]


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


def hold(symbol, legs, sessions, chain_on, close, width, points=None) -> dict:
    """Mark at each close after the entry. With `points`, a close past a side's decision point rolls that
    side first (once a side). Then taken at half the net credit before `close`, else closed there. The
    net credit is the opening credit less what the rolls paid; risk is the width less it, at its largest.
    A position open at the last stored session is marked there and pays no close."""
    cash = -value(legs)
    risk = 100.0 * width - cash
    cost = costs(symbol, legs, "q0", False)
    done: set = set()
    rolls: list[dict] = []
    stale, last, why = 0, None, "last stored session"
    for s in sessions:
        if s > close:
            break
        last = s
        ch = chain_on(s)
        stale += remark(legs, ch) > 0
        if points is not None and s < close and ch not in (None, NOT_FETCHED) and ch.forward:
            side = tested(ch.forward, points, done)
            if side is not None:
                done.add(side)
                new = roll_legs(ch, legs, side, width)
                if new is None:
                    rolls.append({"date": s, "side": side, "rolled": False})
                else:
                    old = [lg for lg in legs if lg["right"] == side]
                    cash += value(old) - value(new)
                    cost += costs(symbol, old, "q", True) + costs(symbol, new, "q0", False)
                    legs = [lg for lg in legs if lg["right"] != side] + new
                    risk = max(risk, 100.0 * width - cash)
                    rolls.append({"date": s, "side": side, "rolled": True})
        if s < close and cash > 0 and -value(legs) <= (1.0 - SPEC["take_profit"]) * cash:
            why = "take profit"
            break
        if s == close:
            why = "21 days"
            break
    if why != "last stored session":
        cost += costs(symbol, legs, "q", True)
    return {
        "gross": cash + value(legs),
        "cost": cost,
        "exit": last,
        "why": why,
        "stale": stale,
        "bp": max(risk, 1.0),
        "rolls": rolls,
    }


def run_entry(c: dict, chains) -> dict:
    """Both arms of one entry. `chains(symbol, expiry)` → (sessions, chain_on)."""
    sessions, chain_on = chains(c["symbol"], c["expiry"])
    ch0 = chain_on(c["entry"])
    got = open_entry(ch0)
    if "skip" in got or "rule_skip" in got:
        return got
    after = [s for s in sessions if s > c["entry"]]
    fwd0 = ch0.forward
    points = decision_points(fwd0, got["put"]["strike"], got["call"]["strike"])
    out: dict[str, dict] = {}
    for a in ARMS:
        legs = [
            leg(got["put"], -1),
            leg(got["long_put"], +1),
            leg(got["call"], -1),
            leg(got["long_call"], +1),
        ]
        delta = position_delta(ch0, legs)
        h = hold(
            c["symbol"], legs, after, chain_on, c["close"], got["width"], points if a == "roll" else None
        )
        ch1 = chain_on(h["exit"]) if h["exit"] else None
        h["fwd0"] = fwd0
        h["fwd1"] = ch1.forward if ch1 not in (None, NOT_FETCHED) and ch1.forward else fwd0
        h["delta"] = delta
        h["iv0"] = atm_iv(ch0)
        h["iv1"] = atm_iv(ch1)
        h["days"] = max(calendars.days_between(c["entry"], h["exit"] or c["entry"]), 1)
        out[a] = h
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
        "rolled": sum(1 for r in a["rolls"] if r["rolled"]),
        "refused": sum(1 for r in a["rolls"] if not r["rolled"]),
        "iv0": a.get("iv0"),
        "iv1": a.get("iv1"),
    }


# ------------------------------------------------------------------------------------------------
# Pure: what is reported beside the verdict.


def iv_keys(rows: list[dict]) -> dict:
    """Each trade's entry-IV third against its name's own entries (read over the whole sample:
    hindsight, a report only) and whether IV rose or fell to the exit, keyed by (symbol, date)."""
    by_name: dict[str, list[float]] = {}
    for r in rows:
        if r.get("iv0") is not None:
            by_name.setdefault(r.get("symbol") or "", []).append(r["iv0"])
    out = {}
    for r in rows:
        ivs = sorted(by_name.get(r.get("symbol") or "", []))
        if r.get("iv0") is None or len(ivs) < 3:
            third = "unknown"
        else:
            rank = sum(1 for x in ivs if x < r["iv0"]) / len(ivs)
            third = "low" if rank < 1 / 3 else "middle" if rank < 2 / 3 else "high"
        if r.get("iv0") is None or r.get("iv1") is None:
            move = "unknown"
        else:
            move = "rose" if r["iv1"] > r["iv0"] else "fell"
        out[(r.get("symbol"), r["date"])] = {"entry_iv": third, "iv_change": move}
    return out


def iv_report(rows: list[dict], keys: dict) -> dict:
    """An arm's trades in each entry-IV third and each IV move: trades, net and return on risk."""
    out: dict[str, dict] = {}
    for cut in ("entry_iv", "iv_change"):
        groups: dict[str, dict] = {}
        for r in rows:
            k = keys.get((r.get("symbol"), r["date"]), {}).get(cut, "unknown")
            g = groups.setdefault(k, {"n": 0, "net": 0.0, "bp": 0.0})
            g["n"] += 1
            g["net"] += r["net"]
            g["bp"] += r["bp"]
        out[cut] = {
            k: {
                "n": g["n"],
                "net": round(g["net"], 2),
                "return_on_risk": round(g["net"] / g["bp"], 4) if g["bp"] else None,
            }
            for k, g in sorted(groups.items())
        }
    return out


def _paired_stats(diffs: list[float]) -> dict:
    n = len(diffs)
    mean = sum(diffs) / n if n else None
    t = None
    if n > 1:
        sd = math.sqrt(sum((d - mean) ** 2 for d in diffs) / (n - 1))
        t = mean / (sd / math.sqrt(n)) if sd > 0 else None
    return {"n": n, "mean": mean, "t": t}


def paired(arms: dict[str, list[dict]], keys: dict | None = None) -> dict:
    """The roll's return on risk less the condor's on the same entry: n, mean, t, MDE and the verdict
    of the roll's own bar (mean above zero at `paired_t_bar`); beside it, the same by IV cut."""
    base = {(r["symbol"], r["date"]): r for r in arms.get("condor", [])}
    diffs: list[tuple] = []
    for r in arms.get("roll", []):
        b = base.get((r.get("symbol"), r["date"]))
        if b and r["bp"] and b["bp"]:
            diffs.append(((r.get("symbol"), r["date"]), r["net"] / r["bp"] - b["net"] / b["bp"]))
    st = _paired_stats([d for _, d in diffs])
    ok = (
        st["n"] >= RULE["min_n"]
        and st["t"] is not None
        and st["mean"] > 0
        and st["t"] >= SPEC["paired_t_bar"]
    )
    out = {
        "n": st["n"],
        "mean": round(st["mean"], 4) if st["mean"] is not None else None,
        "t": round(st["t"], 2) if st["t"] is not None else None,
        "mde": core_robustness.planned_mde([d for _, d in diffs], st["n"]) if st["n"] > 1 else None,
        "verdict": "pass" if ok else "fail",
    }
    if keys:
        by: dict[str, dict] = {}
        for cut in ("entry_iv", "iv_change"):
            groups: dict[str, list[float]] = {}
            for k, d in diffs:
                groups.setdefault(keys.get(k, {}).get(cut, "unknown"), []).append(d)
            by[cut] = {}
            for g, ds in sorted(groups.items()):
                s = _paired_stats(ds)
                by[cut][g] = {
                    "n": s["n"],
                    "mean": round(s["mean"], 4) if s["mean"] is not None else None,
                    "t": round(s["t"], 2) if s["t"] is not None else None,
                }
        out["by_iv"] = by
    return out


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one arm: its trades, how they closed, its rolls."""
    return {
        "n": len(rows),
        "names": len({r.get("symbol") for r in rows}),
        "closed": dict(Counter(r.get("why", "") for r in rows)),
        "rolled": sum(r.get("rolled", 0) for r in rows),
        "roll_refused": sum(r.get("refused", 0) for r in rows),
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
    write_text_atomic(common.out_dir(145) / "plan.json", json.dumps(doc))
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
        elif "rule_skip" in got:
            why[f"rule: {got['rule_skip']}"] += 1
        else:
            r = rate(c["entry"])
            for a in ARMS:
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
    """The kit's verdict block by RULE with each arm's `why`, the name-half check and the roll's paired
    bar, and beside it the IV split, the cost stresses, why entries were skipped and how trades closed."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": 145, **block}
    doc["name_halves"] = name_split(block, arms)
    keys = iv_keys(arms.get("condor", []))
    pair = paired(arms, keys)
    doc["roll_less_condor_return_on_risk"] = pair
    arm = block["arms"].get("roll")
    if arm and arm["verdict"] == "pass" and pair["verdict"] != "pass":
        arm["verdict"] = "fail"
        arm["why"] = f"passed its bars, not the paired bar over the condor (t {pair['t']})"
        block["verdict"]["roll"] = "fail"
    doc["verdict"] = block["verdict"]
    doc["arms"] = block["arms"]
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    doc["iv"] = {a: iv_report(rows, keys) for a, rows in arms.items() if rows}
    side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side))
        doc["beside"] = {
            k: {x: y for x, y in v.items() if x in ("verdict", "why", "parts")}
            for k, v in own["arms"].items()
        }
    for k in ("skips", "exits", "stale_marks", "planned", "names"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`)."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 145, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
