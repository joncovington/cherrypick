"""Item 156: a video's laddered SPX iron condor, opened each Tuesday 45 days out, held to settlement.

The declaration is research/items/item156.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: each Tuesday from 2020 that is a full session, its SPXW expiry 45 days later (the Friday, or
  the Thursday before it when the Friday is a holiday) once that expiry has settled. Writes the frozen
  entries (`plan.json`) and one end-of-day chain request per entry, entry through expiry.
- `study`: each entry's condor at the close: the short put and call nearest the forward less and plus
  the expected move (forward x at-the-money IV x root of the days over 365), a $20 put spread and a
  $10 call spread. `ladder` (judged) opens only while fewer than `max_open` of its earlier condors are
  open, buys a side back at the first close its vertical costs `buyback` or less, and settles the rest
  on SPX's official close. Beside it, never judged: `half21`, the same entries taken at half the credit
  or closed 21 days out (item 59's exits), each arm under the cost stresses, and `ladder` by MEIC's VIX
  band on the entry's prior VIX close.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from datetime import date, timedelta

from cherrypick.core import calendar as cal
from cherrypick.core import fees, legbars, volindex
from cherrypick.core import progress as core_progress
from cherrypick.core import robustness as core_robustness
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import calendars, chainsource, checks, cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars on `ladder`'s trades. One run from 2020, no split: every trade is read once.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 156},
    "delta": True,
    "splits": [],
    # More than this share of the eligible entries unpriced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

#: The trade, declared (research/items/item156.md states each in words).
SPEC = {
    "first_entry": "2020-01-07",
    "expiry_days": 45,  # the Friday 45 days after a Tuesday
    "put_width": 20.0,
    "call_width": 10.0,
    "max_open": 4,
    "buyback": 0.20,  # a side's vertical at mid, per share
    "half21": {"take_profit": 0.5, "close_days": 21},
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    "cost_stress": 1.5,
    "cost_reported": 2.0,
}
SYMBOL = "SPXW"
FEE_SYMBOL = "SPX"
ARMS = ("ladder",)
BESIDE = ("half21",)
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


def expiry_for(entry: date) -> date | None:
    """The SPXW expiry `expiry_days` after a Tuesday (a Friday), or the Thursday before it when the
    Friday is a holiday; None when neither trades."""
    fri = entry + timedelta(days=SPEC["expiry_days"])
    for d in (fri, fri - timedelta(days=1)):
        if cal.is_trading_day(d):
            return d
    return None


def plan_entries(today: date) -> dict:
    """Every Tuesday from `first_entry` that is a full session and whose expiry settled before
    `today`. A Tuesday that is not a full session, or has no expiry, is counted by why, never entered."""
    d = date.fromisoformat(SPEC["first_entry"])
    entries, skipped = [], Counter()
    while d + timedelta(days=SPEC["expiry_days"]) < today:
        e = expiry_for(d)
        if e is None:
            skipped["no expiry"] += 1
        elif not cal.is_trading_day(d):
            skipped["holiday Tuesday"] += 1
        elif cal.is_early_close(d):
            skipped["half-day Tuesday"] += 1
        else:
            entries.append({"entry": d.isoformat(), "expiry": e.isoformat()})
        d += timedelta(days=7)
    reqs = [
        {"symbol": SYMBOL, "expiration": c["expiry"], "start": c["entry"], "through": c["expiry"]}
        for c in entries
    ]
    return {"spec": SPEC, "entries": entries, "requests": reqs, "calendar_skips": dict(skipped)}


def close_session(expiry: str) -> str:
    """`half21`'s close: the first trading session 21 calendar days or fewer before the expiry."""
    d = date.fromisoformat(expiry) - timedelta(days=SPEC["half21"]["close_days"])
    while not cal.is_trading_day(d):
        d += timedelta(days=1)
    return d.isoformat()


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
    """The legs' value at their last mids, dollars (negative for a net short)."""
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


def expected_move(forward: float, iv: float, days: int) -> float:
    """The cycle's one-standard-deviation move: forward x IV x root of calendar days over 365."""
    return forward * iv * math.sqrt(max(days, 1) / 365.0)


def nearest_short(chain, right: str, target: float) -> dict | None:
    """The two-sided out-of-the-money short nearest `target` (a tie goes further from the money)."""
    f = chain.forward
    ks = [
        k for k, q in chain.by[right].items() if legbars.two_sided(q) and (k < f if right == "P" else k > f)
    ]
    if not ks:
        return None
    sign = 1.0 if right == "P" else -1.0
    return chain.by[right][min(ks, key=lambda k: (abs(k - target), sign * k))]


def open_entry(chain, entry: str, expiry: str) -> dict:
    """The condor's four legs on one chain, {"skip": why} (unpriced) or {"rule_skip": why}."""
    if chain is None:
        return {"skip": "no chain"}
    if chain is NOT_FETCHED:
        return {"skip": NOT_FETCHED}
    if not meets_floor(chain):
        return {"skip": "below floor"}
    if chain.forward is None:
        return {"skip": "no forward"}
    iv = atm_iv(chain)
    if not iv:
        return {"skip": "no at-the-money IV"}
    em = expected_move(chain.forward, iv, calendars.days_between(entry, expiry))
    p = nearest_short(chain, "P", chain.forward - em)
    c = nearest_short(chain, "C", chain.forward + em)
    if p is None or c is None:
        return {"skip": "no shorts"}
    lp = chain.by["P"].get(round(p["strike"] - SPEC["put_width"], 4))
    lc = chain.by["C"].get(round(c["strike"] + SPEC["call_width"], 4))
    if lp is None or lc is None or not common.two_sided(lp) or not common.two_sided(lc):
        return {"skip": "no wings"}
    credit = _mid(p) + _mid(c) - _mid(lp) - _mid(lc)
    if credit <= 0:
        return {"rule_skip": "no credit at mid"}
    return {"put": p, "call": c, "long_put": lp, "long_call": lc, "credit": credit, "em": em, "iv": iv}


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


def costs(legs: list[dict], quotes: str, closing: bool) -> float:
    """Fees and the suite's slippage model on opening ("q0") or closing ("q") `legs`."""
    if not legs:
        return 0.0
    sells = sum(1 for lg in legs if (lg["qty"] < 0) != closing)
    fee = (fees.ic_close_fee if closing else fees.ic_open_fee)(
        FEE_SYMBOL, 1, legs=len(legs), sell_legs=sells, ndigits=4
    )
    return fee + fees.slippage_dollars([lg[quotes] for lg in legs], 1, {}, symbol=FEE_SYMBOL)


def settle(legs: list[dict], price: float) -> tuple[float, int]:
    """Cash from settling `legs` at `price` (intrinsic), and how many settle in the money."""
    cash, itm = 0.0, 0
    for lg in legs:
        k = lg["strike"]
        intrinsic = max(k - price, 0.0) if lg["right"] == "P" else max(price - k, 0.0)
        if intrinsic > 0:
            itm += 1
        cash += 100.0 * lg["qty"] * intrinsic
    return cash, itm


def vertical(legs: list[dict], right: str) -> float:
    """What closing `right`'s vertical costs at its last mids, per share."""
    return -sum(lg["qty"] * lg["last"] for lg in legs if lg["right"] == right)


def hold_ladder(legs, sessions, chain_on, expiry, price) -> dict:
    """The video's rule: at each close before the expiry, a side whose vertical costs `buyback` or less
    is bought back; whatever is open at the expiry settles at `price` (None: unpriced)."""
    cash = -value(legs)
    cost = costs(legs, "q0", False)
    stale, buybacks = 0, []
    for s in sessions:
        if s >= expiry:
            break
        stale += remark(legs, chain_on(s)) > 0
        for side in ("P", "C"):
            if any(lg["right"] == side for lg in legs) and vertical(legs, side) <= SPEC["buyback"]:
                out = [lg for lg in legs if lg["right"] == side]
                cash += value(out)
                cost += costs(out, "q", True)
                legs = [lg for lg in legs if lg["right"] != side]
                buybacks.append({"date": s, "side": side})
        if not legs:
            return {"gross": cash, "cost": cost, "exit": s, "why": "both sides bought back",
                    "stale": stale, "buybacks": buybacks}  # fmt: skip
    if price is None:
        return {"unpriced": "no settlement price"}
    got, itm = settle(legs, price)
    return {
        "gross": cash + got,
        "cost": cost + fees.ic_expire_fee(itm),
        "exit": expiry,
        "why": "settled" if not buybacks else "one side bought back, settled",
        "stale": stale,
        "buybacks": buybacks,
    }


def hold_half21(legs, sessions, chain_on, expiry) -> dict:
    """Item 59's exits on the same entry: taken at half the credit before the 21-day session, else
    closed there at mid; a position open at the last stored session is marked there, no close paid."""
    cash = -value(legs)
    cost = costs(legs, "q0", False)
    close = close_session(expiry)
    stale, last, why = 0, None, "last stored session"
    for s in sessions:
        if s > close:
            break
        last = s
        stale += remark(legs, chain_on(s)) > 0
        if s < close and -value(legs) <= (1.0 - SPEC["half21"]["take_profit"]) * cash:
            why = "take profit"
            break
        if s == close:
            why = "21 days"
            break
    if why != "last stored session":
        cost += costs(legs, "q", True)
    return {"gross": cash + value(legs), "cost": cost, "exit": last, "why": why, "stale": stale}


def fresh_legs(got: dict) -> list[dict]:
    return [leg(got["put"], -1), leg(got["long_put"], +1), leg(got["call"], -1), leg(got["long_call"], +1)]


def run_entry(c: dict, chains, settlement: dict[str, float]) -> dict:
    """Both arms of one entry. `chains(expiry)` → (sessions, chain_on); `settlement` SPX's official
    closes by session. The expiry's settlement falls back to the expiry session's forward, counted."""
    sessions, chain_on = chains(c["expiry"])
    ch0 = chain_on(c["entry"])
    got = open_entry(ch0, c["entry"], c["expiry"])
    if "skip" in got or "rule_skip" in got:
        return got
    after = [s for s in sessions if s > c["entry"]]
    price, source = settlement.get(c["expiry"]), "official close"
    if price is None:
        che = chain_on(c["expiry"])
        price = che.forward if che not in (None, NOT_FETCHED) and che.forward else None
        source = "expiry forward"
    lad = hold_ladder(fresh_legs(got), after, chain_on, c["expiry"], price)
    if "unpriced" in lad:
        return {"skip": lad["unpriced"]}
    if lad["why"] != "both sides bought back":
        lad["settled_on"] = source
    half = hold_half21(fresh_legs(got), after, chain_on, c["expiry"])
    fwd0 = ch0.forward
    delta = position_delta(ch0, fresh_legs(got))
    bp = 100.0 * (max(SPEC["put_width"], SPEC["call_width"]) - got["credit"])
    out = {}
    for a, h in (("ladder", lad), ("half21", half)):
        if a == "ladder" and h["exit"] == c["expiry"]:
            fwd1 = price
        else:
            ch1 = chain_on(h["exit"]) if h["exit"] else None
            fwd1 = ch1.forward if ch1 not in (None, NOT_FETCHED) and ch1.forward else fwd0
        h.update({
            "fwd0": fwd0, "fwd1": fwd1, "delta": delta, "bp": max(bp, 1.0), "credit": got["credit"],
            "days": max(calendars.days_between(c["entry"], h["exit"] or c["entry"]), 1),
        })  # fmt: skip
        out[a] = h
    return out


def row(c: dict, a: dict, rate: float, mult: float = 1.0) -> dict:
    """One arm's trade as the kit reads it; `mult` scales its costs (the stresses)."""
    return {
        "date": c["entry"],
        "symbol": SYMBOL,
        "net": round(a["gross"] - mult * a["cost"], 2),
        "bp": round(a["bp"], 2),
        "days": a["days"],
        "rate": rate,
        "financed": checks.financed_delta(a["delta"], a["fwd0"], a["fwd1"], a["bp"], rate, a["days"]),
        "why": a["why"],
        "exit": a["exit"],
        "credit": round(100.0 * a["credit"], 2),
        "buybacks": len(a.get("buybacks", [])),
    }


def open_at(exits: list[str], entry: str) -> int:
    """How many earlier ladder condors are still open at `entry`'s close: those that exit after it."""
    return sum(1 for e in exits if e > entry)


# ------------------------------------------------------------------------------------------------
# Pure: what is reported beside the verdict.


def vix_band(v: float | None) -> str:
    """MEIC's band for a VIX close, `unread` without one."""
    if v is None:
        return "unread"
    return next(name for name, top in volindex.MEIC_BANDS if v <= top)


def summary(rows: list[dict]) -> dict:
    nets = [r["net"] for r in rows]
    bps = sum(r["bp"] for r in rows)
    return {
        "n": len(rows),
        "net": round(sum(nets), 2),
        "return_on_risk": round(sum(nets) / bps, 4) if bps else None,
        "win_share": round(sum(n > 0 for n in nets) / len(nets), 4) if nets else None,
    }


def by_vix_band(rows: list[dict], vix: dict[str, float | None]) -> dict[str, dict]:
    """`ladder` in each of MEIC's VIX bands by the entry's prior VIX close."""
    groups: dict[str, list[dict]] = {name: [] for name, _ in volindex.MEIC_BANDS}
    for r in rows:
        groups.setdefault(vix_band(vix.get(r["date"])), []).append(r)
    return {name: summary(rs) for name, rs in groups.items()}


def paired(a: list[dict], b: list[dict]) -> dict:
    """`a`'s return on risk less `b`'s on the same entry: n, mean, t, MDE. Reported, never judged."""
    base = {r["date"]: r for r in b}
    ds = [
        r["net"] / r["bp"] - base[r["date"]]["net"] / base[r["date"]]["bp"]
        for r in a
        if r["date"] in base and r["bp"] and base[r["date"]]["bp"]
    ]
    n = len(ds)
    mean = sum(ds) / n if n else None
    t = None
    if n > 1:
        sd = math.sqrt(sum((d - mean) ** 2 for d in ds) / (n - 1))
        t = mean / (sd / math.sqrt(n)) if sd > 0 else None
    return {
        "n": n,
        "mean": round(mean, 4) if mean is not None else None,
        "t": round(t, 2) if t is not None else None,
        "mde": core_robustness.planned_mde(ds, n) if n > 1 else None,
    }


def report(rows: list[dict]) -> dict:
    return {**summary(rows), "closed": dict(Counter(r.get("why", "") for r in rows))}


# ------------------------------------------------------------------------------------------------
# The plan and the study.


def requests() -> list[dict]:
    """One end-of-day chain request per entry, entry through expiry. Writes `plan.json`."""
    doc = plan_entries(date.today())
    write_text_atomic(common.out_dir(156) / "plan.json", json.dumps(doc))
    return doc["requests"]


def trading_days(start: str, through: str) -> list[str]:
    d, end, out = date.fromisoformat(start), date.fromisoformat(through), []
    while d <= end:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def chain_reader(inputs, conn, tick=None):
    """`chains(expiry)` → (sessions, chain_on), each session's chain read by key once and kept."""
    seen: dict[str, tuple] = {}

    def chains(expiry: str):
        if expiry not in seen:
            key = (SYMBOL, expiry)
            sessions = sorted({s for a, b in inputs.windows.get(key, []) for s in trading_days(a, b)})
            cache: dict[str, object] = {}

            def chain_on(s: str, expiry=expiry, cache=cache):
                if s not in cache:
                    if tick is not None:
                        tick(s)
                    try:
                        ch = inputs.chain(conn, SYMBOL, s, expiry)
                    except KeyError:
                        ch = NOT_FETCHED
                    if ch is None:
                        st = conn.execute(
                            "SELECT status FROM eod_chain_paths WHERE symbol = ? AND expiration = ?",
                            (SYMBOL, expiry),
                        ).fetchone()
                        ch = None if st and st[0] == "empty" else NOT_FETCHED
                    cache[s] = ch
                return cache[s]

            seen[expiry] = (sessions, chain_on)
        return seen[expiry]

    return chains


STRESSES = (
    (f"costs x{SPEC['cost_stress']}", SPEC["cost_stress"]),
    (f"costs x{SPEC['cost_reported']}", SPEC["cost_reported"]),
)


def trades(inputs, conn, rep: core_progress.Reporter, settlement=None, vix=None) -> common.Fills:
    """Every Tuesday's entry in order, `ladder`'s cap read from its own open condors. Reports overall
    and per symbol as it goes (one count per entry)."""
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {e for s, e, _, _ in inputs.keys if s == SYMBOL}
    entries = [c for c in doc["entries"] if c["expiry"] in declared]
    rate = common.rate_reader(10)
    settlement = volindex.closes(FEE_SYMBOL) if settlement is None else settlement
    vix = volindex.closes("VIX") if vix is None else vix
    chains = chain_reader(inputs, conn, lambda s: rep.at("entries", s))
    rep.split("entries", [SYMBOL for _ in entries], unit="entries")
    every = ARMS + BESIDE
    arms: dict[str, list[dict]] = {a: [] for a in every}
    beside: dict[str, list[dict]] = {f"{a}@{s}": [] for a in every for s, _ in STRESSES}
    coverage = {a: {"eligible": [], "skipped": []} for a in every}
    why: Counter = Counter()
    exits: Counter = Counter()
    settled: Counter = Counter()
    open_exits: list[str] = []
    stale = 0
    for c in entries:
        if open_at(open_exits, c["entry"]) >= SPEC["max_open"]:
            why["rule: at the open limit"] += 1
        else:
            got = run_entry(c, chains, settlement)
            if "skip" in got:
                why[got["skip"]] += 1
                for a in every:
                    coverage[a]["eligible"].append(c["entry"])
                    coverage[a]["skipped"].append(c["entry"])
            elif "rule_skip" in got:
                why[f"rule: {got['rule_skip']}"] += 1
            else:
                r = rate(c["entry"])
                open_exits.append(got["ladder"]["exit"])
                settled[got["ladder"].get("settled_on", "not settled")] += 1
                for a in every:
                    coverage[a]["eligible"].append(c["entry"])
                    arms[a].append(row(c, got[a], r))
                    for s, mult in STRESSES:
                        beside[f"{a}@{s}"].append(row(c, got[a], r, mult))
                    exits[f"{a}: {got[a]['why']}"] += 1
                    stale += got[a].get("stale", 0)
        rep.advance("entries", key=SYMBOL, current=c["entry"])
    prior = {}
    for r in arms["ladder"]:
        got = volindex.before(vix, r["date"], 1)
        prior[r["date"]] = got[-1] if got else None
    extra = {
        "coverage": {a: coverage[a] for a in ARMS},
        "half21": arms["half21"],
        "beside_arms": beside,
        "vix": prior,
        "skips": dict(why),
        "calendar_skips": doc.get("calendar_skips", {}),
        "exits": dict(exits),
        "settled_on": dict(settled),
        "stale_marks": stale,
        "planned": len(doc["entries"]),
    }
    return common.Fills({a: arms[a] for a in ARMS}, extra=extra)


def _reported_rule() -> dict:
    return {k: v for k, v in RULE.items() if k != "coverage"}


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block on `ladder` by RULE with its `why`; beside it `half21` on the kit's bars
    and paired against `ladder`, the cost stresses, the VIX bands, and why entries were skipped."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": 156, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
    half = extra.get("half21") or []
    if half:
        side["half21"] = half
        doc["ladder_less_half21_return_on_risk"] = paired(arms.get("ladder", []), half)
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side))
        doc["beside"] = {
            k: {x: y for x, y in v.items() if x in ("verdict", "why", "parts")}
            for k, v in own["arms"].items()
        }
    if "vix" in extra:
        doc["vix_bands"] = by_vix_band(arms.get("ladder", []), extra["vix"])
    for k in ("skips", "calendar_skips", "exits", "settled_on", "stale_marks", "planned"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`)."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 156, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
