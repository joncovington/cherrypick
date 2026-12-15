"""Item 140: a video's jade lizard on SLV every week: as shown, with a put wing, and with its repair roll.

The declaration is research/items/item140.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: lay out every week's entry session from 2020-01-02 (the week's first trading session), the
  standard monthly nearest 39 days out, the session it closes on (the first 21 days or fewer before
  it), and the monthly a repair rolls into. Writes the frozen entries (`plan.json`) and one chain
  request per monthly, from its first entry or roll through its 21-day close (`path_requests.json`).
- `study`: each entry's lizard (short put nearest -0.25 delta; a call spread one listed strike
  step wide, the farthest whose credit with the put's is above that width) marked at each close's mid,
  closed at half its credit
  before the 21-day session or at that session. Three arms on the same entries: `lizard` as shown,
  `winged` with a long put $3 under the short put, `repair` rolling an in-the-money put once down and out
  into the next monthly, paid for by a new call spread. Each judged by the declared RULE.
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
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 140},
    "delta": True,
    "splits": [],
    # More than this share of an arm's eligible entries unpriced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

#: The trade, declared (research/items/item140.md states each in words).
SPEC = {
    "symbol": "SLV",
    "first_entry": "2020-01-02",
    "target_days": 39,
    "close_days": 21,
    "put_delta": 0.25,
    # The call spread's width is the narrowest strike step listed above the forward on the entry's chain,
    # and the whole credit must be above it: no upside risk (`call_width`).
    "wing_below": 3.0,
    "take_profit": 0.5,
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    "cost_stress": 1.5,
    "cost_reported": 2.0,
    "stress_fill_frac": 0.25,
}
ARMS = ("lizard", "winged", "repair")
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


def close_session(expiry: str) -> str:
    """The first trading session 21 calendar days or fewer before `expiry`."""
    d = date.fromisoformat(expiry) - timedelta(days=SPEC["close_days"])
    while not cal.is_trading_day(d):
        d += timedelta(days=1)
    return d.isoformat()


def week_starts(first: date, last: date) -> list[str]:
    """Each week's first trading session from `first` through `last`."""
    out, seen = [], set()
    d = first
    while d <= last:
        wk = d.isocalendar()[:2]
        if cal.is_trading_day(d) and wk not in seen:
            seen.add(wk)
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def target_expiry(entry: str, monthlies: list[str]) -> str | None:
    """The monthly nearest `target_days` out among those whose 21-day close falls after `entry`, the
    earlier on a tie."""
    ok = [e for e in monthlies if close_session(e) > entry]
    if not ok:
        return None
    return min(ok, key=lambda e: (abs(calendars.days_between(entry, e) - SPEC["target_days"]), e))


def next_monthly(expiry: str, monthlies: list[str]) -> str | None:
    later = [e for e in monthlies if e > expiry]
    return later[0] if later else None


def plan_entries(today: date) -> dict:
    """Every week's entry whose 21-day close is before `today`, its monthly, close session and the
    monthly a repair rolls into, and the paths they read."""
    first = date.fromisoformat(SPEC["first_entry"])
    monthlies = [e.isoformat() for e in calendars.monthlies_between(first, today + timedelta(days=200))]
    entries = []
    for s in week_starts(first, today):
        e = target_expiry(s, monthlies)
        if e is None or close_session(e) >= today.isoformat():
            continue
        entries.append(
            {"entry": s, "expiry": e, "close": close_session(e), "roll_to": next_monthly(e, monthlies)}
        )
    paths: dict[str, list[str]] = {}
    for c in entries:
        paths.setdefault(c["expiry"], []).append(c["entry"])
        if c["roll_to"]:
            paths.setdefault(c["roll_to"], []).append(c["close"])
    reqs = [
        {"symbol": SPEC["symbol"], "expiration": e, "start": min(starts), "through": close_session(e)}
        for e, starts in sorted(paths.items())
    ]
    return {"spec": SPEC, "entries": entries, "requests": reqs}


# ------------------------------------------------------------------------------------------------
# Pure: legs, entries, marks.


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
    """A leg held: +1 long, -1 short, one contract; its quote at entry, its last quote and mid."""
    return {
        "right": q["right"],
        "strike": q["strike"],
        "qty": qty,
        "q0": dict(q),
        "q": dict(q),
        "last": _mid(q),
    }


def call_width(chain) -> float | None:
    """The narrowest step between listed call strikes above the forward, or None (fewer than two)."""
    if chain.forward is None:
        return None
    ks = sorted(k for k in chain.by["C"] if k > chain.forward)
    steps = [round(b - a, 4) for a, b in zip(ks, ks[1:], strict=False) if b > a]
    return min(steps) if steps else None


def call_spread(chain, put_credit: float, need: float = 0.0) -> list[dict] | None:
    """The farthest out-of-the-money call spread one `call_width` wide whose credit with `put_credit`
    is above both the width (no upside risk) and `need`, or None. Both strikes listed, the short side
    quoted with a bid, the long side two-sided."""
    calls = chain.by["C"]
    width = call_width(chain)
    if width is None:
        return None
    need = max(need, width)
    best = None
    for k in sorted(calls):
        if k <= chain.forward:
            continue
        lo, hi = calls[k], calls.get(round(k + width, 4))
        if hi is None or not legbars.two_sided(lo) or not common.two_sided(hi):
            continue
        if put_credit + _mid(lo) - _mid(hi) > need:
            best = (lo, hi)
    return None if best is None else [leg(best[0], -1), leg(best[1], +1)]


def position_delta(chain, legs: list[dict]) -> float:
    """The position's delta in shares (Black-76 off the chain's parity forward); 0 for an unpriced leg."""
    return sum(100.0 * lg["qty"] * (chain.delta(lg["q0"]) or 0.0) for lg in legs)


def open_lizard(chain) -> dict:
    """The lizard on one chain: its legs, or {"skip": why} (unpriced), or {"rule_skip": why} (no call
    spread lifts the credit above the call width: the rule's choice, not an unpriced entry)."""
    if chain is None:
        return {"skip": "no chain"}
    if chain is NOT_FETCHED:
        return {"skip": NOT_FETCHED}
    if not meets_floor(chain):
        return {"skip": "below floor"}
    if chain.forward is None:
        return {"skip": "no forward"}
    p = chain.nearest("P", SPEC["put_delta"])
    if p is None or not legbars.two_sided(p):
        return {"skip": "no put"}
    cs = call_spread(chain, _mid(p))
    if cs is None:
        return {"rule_skip": "credit not above the call width"}
    legs = [leg(p, -1), *cs]
    return {"legs": legs, "delta": position_delta(chain, legs)}


def wing(chain, short_put: dict) -> dict | None:
    """The listed put strike under the short put nearest $3 below it, quoted (a zero bid allowed); the
    lower on a tie."""
    want = short_put["strike"] - SPEC["wing_below"]
    ks = [k for k in chain.by["P"] if k < short_put["strike"] and common.two_sided(chain.by["P"][k])]
    if not ks:
        return None
    return leg(chain.by["P"][min(ks, key=lambda x: (abs(x - want), x))], +1)


def value(legs: list[dict]) -> float:
    """The position's value at its legs' last mids, dollars (negative for a net short)."""
    return sum(100.0 * lg["qty"] * lg["last"] for lg in legs)


def remark(legs: list[dict], chain) -> int:
    """Update each leg's last mid from `chain`; a leg unquoted that day keeps its last. Returns how many
    legs kept their last mid."""
    stale = 0
    for lg in legs:
        q = chain.by[lg["right"]].get(lg["strike"]) if chain not in (None, NOT_FETCHED) else None
        if q is not None and common.two_sided(q):
            lg["last"], lg["q"] = _mid(q), dict(q)
        else:
            stale += 1
    return stale


def costs(legs: list[dict], quotes: str, mult: float, fill: str, closing: bool) -> float:
    """Fees and the slippage model on opening (`quotes` "q0") or closing ("q") `legs`, times `mult`;
    `fill` "quarter" is the quarter-spread stress."""
    sells = sum(1 for lg in legs if (lg["qty"] < 0) != closing)
    fee = (fees.ic_close_fee if closing else fees.ic_open_fee)(
        SPEC["symbol"], 1, legs=len(legs), sell_legs=sells, ndigits=4
    )
    cfg = (
        {"tastytrade_costs": {"slippage_frac_of_spread": SPEC["stress_fill_frac"]}}
        if fill == "quarter"
        else {}
    )
    slip = fees.slippage_dollars([lg[quotes] for lg in legs], 1, cfg, symbol=SPEC["symbol"])
    return mult * (fee + slip)


def copy_legs(legs: list[dict]) -> list[dict]:
    return [dict(lg) for lg in legs]


# ------------------------------------------------------------------------------------------------
# Pure: one entry, held to its take-profit or its 21-day close.


def hold(legs: list[dict], sessions: list[str], chain_on, close: str, credit: float) -> dict:
    """Walk `sessions` (after the entry) through `close`, marking at each close: taken at half the
    credit on a session before `close`, else closed at `close`. The exit, why, and the sessions a leg
    kept its last mid."""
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


def _forward(chain_on, session, fallback):
    ch = chain_on(session) if session else None
    return ch.forward if ch not in (None, NOT_FETCHED) and ch.forward else fallback


def settle(legs, credit, h, open_cost, chain_on, fwd0, bp, mult, fill) -> dict:
    """An arm's trade once held: the change in mark less the costs; a position still open at the last
    stored session is marked there and pays no close."""
    pays = h["why"] != "last stored session"
    close_cost = costs(legs, "q", mult, fill, True) if pays else 0.0
    return {
        "net": value(legs) + credit - open_cost - close_cost,
        "exit": h["exit"],
        "why": h["why"],
        "fwd1": _forward(chain_on, h["exit"], fwd0),
        "bp": bp,
        "stale": h["stale"],
    }


def run_entry(c: dict, chains, mult: float = 1.0, fill: str = "model") -> dict:
    """The three arms of one entry. `chains(expiry)` returns (sessions, chain_on) for a requested path;
    `chain_on(session)` the session's chain, None (stored empty) or NOT_FETCHED."""
    sessions, chain_on = chains(c["expiry"])
    ch0 = chain_on(c["entry"])
    got = open_lizard(ch0)
    if "skip" in got or "rule_skip" in got:
        return got
    legs, fwd0 = got["legs"], ch0.forward
    credit = -value(legs)
    after = [s for s in sessions if s > c["entry"]]
    open_a = costs(legs, "q0", mult, fill, False)
    out: dict[str, dict] = {}

    # lizard, as shown: cash-secured, the put's strike value less the credit.
    a_legs = copy_legs(legs)
    h = hold(a_legs, after, chain_on, c["close"], credit)
    out["lizard"] = settle(
        a_legs, credit, h, open_a, chain_on, fwd0, 100.0 * legs[0]["strike"] - credit, mult, fill
    )
    out["lizard"]["delta"] = got["delta"]

    # winged: the same with a put about $3 under the short put. At risk: the larger of the put spread's
    # width and the call spread's width, less the credit.
    w = wing(ch0, legs[0])
    if w is None:
        out["winged"] = {"skip": "no wing"}
    else:
        b_legs = copy_legs(legs) + [w]
        b_credit = -value(b_legs)
        cw = legs[2]["strike"] - legs[1]["strike"]
        risk = max(100.0 * (legs[0]["strike"] - w["strike"]), 100.0 * cw) - b_credit
        hb = hold(b_legs, after, chain_on, c["close"], b_credit)
        out["winged"] = settle(
            b_legs,
            b_credit,
            hb,
            costs(b_legs, "q0", mult, fill, False),
            chain_on,
            fwd0,
            max(risk, 1.0),
            mult,
            fill,
        )
        out["winged"]["delta"] = position_delta(ch0, b_legs)

    # repair: the lizard until its 21-day close; a put in the money there (the forward under its strike)
    # is closed with the call spread and rolled once into the next monthly.
    out["repair"] = dict(out["lizard"])
    if h["why"] == "21 days" and c.get("roll_to"):
        chc = chain_on(c["close"])
        if chc not in (None, NOT_FETCHED) and chc.forward and chc.forward < legs[0]["strike"]:
            out["repair"] = roll(c, a_legs, credit, open_a, chains, mult, fill, fwd0)
            out["repair"]["delta"] = got["delta"]
    for a in ARMS:
        if "skip" not in out[a]:
            out[a]["days"] = max(calendars.days_between(c["entry"], out[a]["exit"] or c["entry"]), 1)
            out[a]["fwd0"] = fwd0
    return out


def roll_put(chain, strike: float, buy_back: float):
    """Down and out: the lowest listed put at or under `strike` on the next monthly, quoted with a bid,
    that with the farthest call spread takes in at least `buy_back` at mid; (put, call legs) or None."""
    for k in sorted(x for x in chain.by["P"] if x <= strike):
        p = chain.by["P"][k]
        if not legbars.two_sided(p):
            continue
        cs = call_spread(chain, _mid(p), buy_back - 1e-9)
        if cs is not None:
            return p, cs
    return None


def roll(c, old_legs, old_credit, old_open_cost, chains, mult, fill, fwd0) -> dict:
    """At the 21-day close, buy the lizard back and sell the next monthly's put at the same strike or
    lower (`roll_put`) with a call spread, the roll netting zero or a credit at mid. No such pair, or
    no chain: the lizard closes there as shown (`roll refused`)."""
    buy_back = -value(old_legs)
    closing = costs(old_legs, "q", mult, fill, True)
    base = value(old_legs) + old_credit - old_open_cost - closing
    old_bp = 100.0 * old_legs[0]["strike"] - old_credit
    sessions, chain_on = chains(c["roll_to"])
    ch = chain_on(c["close"])
    refused = {"net": base, "exit": c["close"], "why": "roll refused", "fwd1": None, "bp": old_bp, "stale": 0}
    if ch in (None, NOT_FETCHED) or ch.forward is None or not meets_floor(ch):
        return refused
    pick = roll_put(ch, old_legs[0]["strike"], buy_back / 100.0)
    if pick is None:
        return refused
    p, cs = pick
    new = [leg(p, -1), *cs]
    credit = -value(new)
    after = [s for s in sessions if s > c["close"]]
    h = hold(new, after, chain_on, close_session(c["roll_to"]), credit)
    got = settle(
        new, credit, h, costs(new, "q0", mult, fill, False), chain_on, ch.forward,
        max(old_bp, 100.0 * p["strike"] - credit), mult, fill,
    )  # fmt: skip
    got["net"] += base
    got["exit"] = got["exit"] or c["close"]
    got["why"] = "rolled, " + h["why"]
    return got


def row(c: dict, a: dict, rate: float) -> dict:
    """One arm's trade as the kit reads it."""
    fwd1 = a["fwd1"] or a["fwd0"]
    return {
        "date": c["entry"],
        "net": round(a["net"], 2),
        "bp": round(a["bp"], 2),
        "days": a["days"],
        "rate": rate,
        "financed": checks.financed_delta(a["delta"], a["fwd0"], fwd1, a["bp"], rate, a["days"]),
        "why": a["why"],
    }


# ------------------------------------------------------------------------------------------------
# The plan and the study.


def requests() -> list[dict]:
    """One chain request per monthly, from its first entry or roll through its 21-day close. Writes
    `plan.json` beside."""
    doc = plan_entries(date.today())
    write_text_atomic(common.out_dir(140) / "plan.json", json.dumps(doc))
    return doc["requests"]


def trading_days(start: str, through: str) -> list[str]:
    d, end, out = date.fromisoformat(start), date.fromisoformat(through), []
    while d <= end:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def chain_reader(inputs, conn, tick=None):
    """`chains(expiry)` → (sessions, chain_on): a requested path's trading days by the calendar and
    each session's chain, read by key once and kept. `tick(session)` is called on each read."""
    seen: dict[str, tuple] = {}

    def chains(expiry: str):
        if expiry not in seen:
            sessions = sorted(
                {s for a, b in inputs.windows.get((SPEC["symbol"], expiry), []) for s in trading_days(a, b)}
            )
            cache: dict[str, object] = {}

            def chain_on(s: str, expiry=expiry, cache=cache):
                if s not in cache:
                    if tick is not None:
                        tick(s)
                    try:
                        ch = inputs.chain(conn, SPEC["symbol"], s, expiry)
                    except KeyError:
                        ch = NOT_FETCHED
                    if ch is None:
                        st = conn.execute(
                            "SELECT status FROM eod_chain_paths WHERE symbol = ? AND expiration = ?",
                            (SPEC["symbol"], expiry),
                        ).fetchone()
                        ch = None if st and st[0] == "empty" else NOT_FETCHED
                    cache[s] = ch
                return cache[s]

            seen[expiry] = (sessions, chain_on)
        return seen[expiry]

    return chains


#: The runs reported beside the verdict, never judged: (suffix, mult, fill).
STRESSES = (
    (f"costs x{SPEC['cost_stress']}", SPEC["cost_stress"], "model"),
    (f"costs x{SPEC['cost_reported']}", SPEC["cost_reported"], "model"),
    ("quarter fill", 1.0, "quarter"),
)


def trades(inputs, conn, rep: core_progress.Reporter) -> common.Fills:
    """Every entry's three arms on the chains the requests file names. Reports overall and per symbol
    as it goes (one count per entry)."""
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {exp for _, exp, _, _ in inputs.keys}
    entries = [c for c in doc["entries"] if c["expiry"] in declared]
    rate = common.rate_reader(10)
    chains = chain_reader(inputs, conn, lambda s: rep.at("entries", s))
    rep.split("entries", [SPEC["symbol"]] * len(entries), unit="entries")
    arms: dict[str, list[dict]] = {a: [] for a in ARMS}
    beside: dict[str, list[dict]] = {f"{a}@{s[0]}": [] for a in ARMS for s in STRESSES}
    coverage = {a: {"eligible": [], "skipped": []} for a in ARMS}
    why: Counter = Counter()
    exits: Counter = Counter()
    stale = 0
    for c in entries:
        if c.get("roll_to") not in declared:
            c = {**c, "roll_to": None}
        got = run_entry(c, chains)
        if "rule_skip" in got:
            why[got["rule_skip"]] += 1
        elif "skip" in got:
            why[got["skip"]] += 1
            for a in ARMS:
                coverage[a]["eligible"].append(c["entry"])
                coverage[a]["skipped"].append(c["entry"])
        else:
            r = rate(c["entry"])
            for a in ARMS:
                coverage[a]["eligible"].append(c["entry"])
                if "skip" in got[a]:
                    coverage[a]["skipped"].append(c["entry"])
                    why[f"{a}: {got[a]['skip']}"] += 1
                    continue
                arms[a].append(row(c, got[a], r))
                exits[f"{a}: {got[a]['why']}"] += 1
                stale += got[a].get("stale", 0)
            for suffix, mult, fill in STRESSES:
                s = run_entry(c, chains, mult, fill)
                for a in ARMS:
                    if "skip" not in s[a]:
                        beside[f"{a}@{suffix}"].append(row(c, s[a], r))
        rep.advance("entries", key=SPEC["symbol"], current=c["entry"])
    extra = {
        "coverage": coverage,
        "beside_arms": beside,
        "skips": dict(why),
        "exits": dict(exits),
        "stale_marks": stale,
        "planned": len(doc["entries"]),
    }
    return common.Fills(arms, extra=extra)


def report(rows: list[dict]) -> dict:
    """What the study reports beside the verdict for one arm: its trades and how they closed."""
    return {"n": len(rows), "closed": dict(Counter(r.get("why", "") for r in rows))}


def _reported_rule() -> dict:
    return {k: v for k, v in RULE.items() if k != "coverage"}


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The result: the kit's verdict block judged by RULE with each arm's one-line `why`, coverage from
    the eligible and skipped entries, and beside it the stress runs under the same bars, why entries
    were skipped, how trades closed, and the repair less the lizard on the same entries."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": 140, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side))
        doc["beside"] = {
            k: {x: y for x, y in v.items() if x in ("verdict", "why", "parts")}
            for k, v in own["arms"].items()
        }
    a = {r["date"]: r["net"] for r in arms.get("lizard", [])}
    b = {r["date"]: r["net"] for r in arms.get("repair", [])}
    paired = [b[d] - a[d] for d in a if d in b]
    doc["repair_less_lizard"] = {
        "n": len(paired),
        "mean": round(sum(paired) / len(paired), 2) if paired else None,
        "mde": core_robustness.planned_mde(paired, len(paired)) if len(paired) > 1 else None,
    }
    for k in ("skips", "exits", "stale_marks", "planned"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`): the requests file, the
    progress file, the rows beside the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 140, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
