"""Item 165: a video's skewed 45-day SPX iron condor, entered only when VIX sits in its upper half.

The declaration is research/items/item165.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: each Tuesday from 2020 that is a full session, its SPXW expiry 45 days later (the Friday, or
  the Thursday before it when the Friday is a holiday) once its 21-day close has passed. Writes the
  frozen entries (`plan.json`) and one end-of-day chain request per entry, entry through expiry.
- `study`: each entry's condor at the close: short the two-sided put nearest 30 delta and call nearest
  25 delta, each spread $10 wide, opened only for a credit of at least half the width. `skewed`
  (judged) is entered only when the prior VIX close ranks at or above the 50th percentile of the 252
  closes before it; it is taken at the first close its profit reaches a quarter of its risk, and when
  a close finds the forward at or above the short call, the put spread is rolled up once to the put
  nearest 30 delta; whatever is open is closed at the session 21 days before the expiry. Beside it,
  never judged: `noroll` (the same, never rolled), `hold` (the same, held to settlement on SPX's
  official close instead of closed at 21 days), `below_gate` (`skewed`'s rule on the Tuesdays the
  gate shut, unpaired), each arm under the cost stresses, and `skewed` by MEIC's VIX band on the
  entry's prior VIX close.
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

#: The kit's three bars on `skewed`'s trades. One run from 2020, no split: every trade is read once.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 165, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    # More than this share of the eligible entries unpriced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

#: The trade, declared (research/items/item165.md states each in words).
SPEC = {
    "first_entry": "2020-01-07",
    "expiry_days": 45,  # the Friday 45 days after a Tuesday
    "close_days": 21,  # closed at the first session 21 calendar days or fewer before the expiry
    "put_delta": 0.30,
    "call_delta": 0.25,
    "width": 10.0,
    "min_credit_share": 0.5,  # credit at mid at least half the width
    "take_profit": 0.25,  # profit at mid, a share of the risk at entry
    "vix_rank": {"lookback": 252, "min": 0.50},
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    "cost_stress": 1.5,
    "cost_reported": 2.0,
}
SYMBOL = "SPXW"
FEE_SYMBOL = "SPX"
ARMS = ("skewed",)
BESIDE = ("noroll", "hold", "below_gate")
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
# Pure: the calendar and the gate.


def expiry_for(entry: date) -> date | None:
    """The SPXW expiry `expiry_days` after a Tuesday (a Friday), or the Thursday before it when the
    Friday is a holiday; None when neither trades."""
    fri = entry + timedelta(days=SPEC["expiry_days"])
    for d in (fri, fri - timedelta(days=1)):
        if cal.is_trading_day(d):
            return d
    return None


def close_session(expiry: str) -> str:
    """The close: the first trading session `close_days` calendar days or fewer before the expiry."""
    d = date.fromisoformat(expiry) - timedelta(days=SPEC["close_days"])
    while not cal.is_trading_day(d):
        d += timedelta(days=1)
    return d.isoformat()


def plan_entries(today: date) -> dict:
    """Every Tuesday from `first_entry` that is a full session and whose 21-day close is before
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
        elif e < today:
            entries.append({"entry": d.isoformat(), "expiry": e.isoformat()})
        d += timedelta(days=7)
    reqs = [
        {
            "symbol": SYMBOL,
            "expiration": c["expiry"],
            "start": c["entry"],
            "through": c["expiry"],
        }
        for c in entries
    ]
    return {"spec": SPEC, "entries": entries, "requests": reqs, "calendar_skips": dict(skipped)}


def vix_rank(vix: dict[str, float], entry: str) -> float | None:
    """The prior VIX close's rank among the `lookback` closes before it: the share strictly below it.
    None without a full lookback."""
    n = SPEC["vix_rank"]["lookback"]
    got = volindex.before(vix, entry, n + 1)
    if len(got) < n + 1:
        return None
    last, window = got[-1], got[:-1]
    return sum(1 for v in window if v < last) / n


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


def nearest_delta(chain, right: str, target: float) -> dict | None:
    """The two-sided out-of-the-money quote whose |delta| is nearest `target` (a tie goes further from
    the money)."""
    f = chain.forward
    best, key = None, None
    for k, q in chain.by[right].items():
        if not legbars.two_sided(q) or not (k < f if right == "P" else k > f):
            continue
        d = chain.delta(q)
        if d is None:
            continue
        kk = (abs(abs(d) - target), k if right == "P" else -k)
        if key is None or kk < key:
            best, key = q, kk
    return best


def vertical_legs(chain, right: str, target: float) -> list[dict] | None:
    """A $`width` short vertical on `right`, short nearest `target` delta; None without both legs."""
    s = nearest_delta(chain, right, target)
    if s is None:
        return None
    k = round(s["strike"] - SPEC["width"] if right == "P" else s["strike"] + SPEC["width"], 4)
    lg = chain.by[right].get(k)
    if lg is None or not common.two_sided(lg):
        return None
    return [leg(s, -1), leg(lg, +1)]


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
    p = vertical_legs(chain, "P", SPEC["put_delta"])
    c = vertical_legs(chain, "C", SPEC["call_delta"])
    if p is None or c is None:
        return {"skip": "no shorts or wings"}
    credit = -value(p + c) / 100.0
    if credit < SPEC["min_credit_share"] * SPEC["width"]:
        return {"rule_skip": "credit under half the width"}
    return {"put": p, "call": c, "credit": credit}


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


def max_loss(legs: list[dict], credit: float) -> float:
    """The condor's worst settlement less the cash it has taken in, dollars, read at every strike. A
    roll that cost more than it collected leaves that cash below zero, so the risk exceeds one width."""
    ks = sorted({lg["strike"] for lg in legs})
    worst = 0.0
    for price in [ks[0] - 1.0, *ks, ks[-1] + 1.0]:
        pay = sum(
            100.0
            * lg["qty"]
            * (max(lg["strike"] - price, 0.0) if lg["right"] == "P" else max(price - lg["strike"], 0.0))
            for lg in legs
        )
        worst = min(worst, pay)
    return -worst - credit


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


def hold(legs, credit, sessions, chain_on, expiry, roll: bool, settle_at: float | None = None) -> dict:
    """The video's exits: taken at the first close whose profit at mid reaches `take_profit` of the
    entry risk; with `roll`, the first close that finds the forward at or above the short call rolls
    the put spread once to the put nearest 30 delta. Without `settle_at`, what is open is closed at mid
    at the 21-day session (a position open at the last stored session is marked there, no close paid).
    With it (`hold`, beside), the condor runs to the expiry and settles at `settle_at`."""
    cash = 100.0 * credit
    cost = costs(legs, "q0", False)
    risk0 = 100.0 * SPEC["width"] - cash
    bp = risk0
    to_expiry = settle_at is not None
    close = expiry if to_expiry else close_session(expiry)
    stale, last, why, rolled = 0, None, "last stored session", None
    for s in sessions:
        if s > close:
            break
        if to_expiry and s == expiry:
            break
        last = s
        ch = chain_on(s)
        stale += remark(legs, ch) > 0
        if cash + value(legs) >= SPEC["take_profit"] * risk0 and s < close:
            why = "take profit"
            break
        if s == close:
            why = "21 days"
            break
        short_call = next(lg["strike"] for lg in legs if lg["right"] == "C" and lg["qty"] < 0)
        if (
            roll
            and rolled is None
            and ch not in (None, NOT_FETCHED)
            and ch.forward
            and ch.forward >= short_call
        ):
            new = vertical_legs(ch, "P", SPEC["put_delta"])
            old = [lg for lg in legs if lg["right"] == "P"]
            if new is None:
                rolled = {"date": s, "done": False}
                continue
            cash += value(old) - value(new)
            cost += costs(old, "q", True) + costs(new, "q0", False)
            legs = [lg for lg in legs if lg["right"] != "P"] + new
            bp = max(bp, max_loss(legs, cash))
            rolled = {"date": s, "done": True}
    if to_expiry and why != "take profit":
        got, itm = settle(legs, settle_at)
        return {"gross": cash + got, "cost": cost + fees.ic_expire_fee(itm), "exit": expiry,
                "why": "settled", "stale": stale, "bp": bp, "rolled": rolled}  # fmt: skip
    if why != "last stored session":
        cost += costs(legs, "q", True)
    return {
        "gross": cash + value(legs),
        "cost": cost,
        "exit": last,
        "why": why,
        "stale": stale,
        "bp": bp,
        "rolled": rolled,
    }


def fresh_legs(got: dict) -> list[dict]:
    return [leg(lg["q0"], lg["qty"]) for lg in got["put"] + got["call"]]


def run_entry(c: dict, chains, settlement: dict[str, float] | None = None) -> dict:
    """Every exit rule on one entry. `chains(expiry)` → (sessions, chain_on); `settlement` SPX's
    official closes by session, for `hold`. Its settlement falls back to the expiry session's forward;
    with neither, `hold` is left out and counted."""
    sessions, chain_on = chains(c["expiry"])
    ch0 = chain_on(c["entry"])
    got = open_entry(ch0)
    if "skip" in got or "rule_skip" in got:
        return got
    after = [s for s in sessions if s > c["entry"]]
    fwd0 = ch0.forward
    delta = position_delta(ch0, fresh_legs(got))
    price, source = (settlement or {}).get(c["expiry"]), "official close"
    if price is None:
        che = chain_on(c["expiry"])
        price = che.forward if che not in (None, NOT_FETCHED) and che.forward else None
        source = "expiry forward"
    rules = [("skewed", True, None), ("noroll", False, None)]
    if price is not None:
        rules.append(("hold", True, price))
    out = {}
    for a, roll, at in rules:
        h = hold(fresh_legs(got), got["credit"], after, chain_on, c["expiry"], roll, at)
        if a == "hold" and h["why"] == "settled":
            h["settled_on"] = source
            fwd1 = price
        else:
            ch1 = chain_on(h["exit"]) if h["exit"] else None
            fwd1 = ch1.forward if ch1 not in (None, NOT_FETCHED) and ch1.forward else fwd0
        h.update({
            "fwd0": fwd0, "fwd1": fwd1, "delta": delta, "bp": max(h["bp"], 1.0), "credit": got["credit"],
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
        "rolled": bool(a.get("rolled") and a["rolled"]["done"]),
    }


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
    """`skewed` in each of MEIC's VIX bands by the entry's prior VIX close."""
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
    return {
        **summary(rows),
        "closed": dict(Counter(r.get("why", "") for r in rows)),
        "rolled": sum(1 for r in rows if r.get("rolled")),
    }


# ------------------------------------------------------------------------------------------------
# The plan and the study.


def requests() -> list[dict]:
    """One end-of-day chain request per entry, entry through expiry. Writes `plan.json`."""
    doc = plan_entries(date.today())
    write_text_atomic(common.out_dir(165) / "plan.json", json.dumps(doc))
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


def trades(inputs, conn, rep: core_progress.Reporter, vix=None, settlement=None) -> common.Fills:
    """Every Tuesday's entry in order; `skewed` and `noroll` where the VIX gate is open, `below_gate`
    (`skewed`'s rule) where it is shut. Reports overall and per symbol as it goes (one count per entry)."""
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {e for s, e, _, _ in inputs.keys if s == SYMBOL}
    entries = [c for c in doc["entries"] if c["expiry"] in declared]
    rate = common.rate_reader(10)
    vix = volindex.closes("VIX") if vix is None else vix
    settlement = volindex.closes(FEE_SYMBOL) if settlement is None else settlement
    chains = chain_reader(inputs, conn, lambda s: rep.at("entries", s))
    rep.split("entries", [SYMBOL for _ in entries], unit="entries")
    every = ARMS + BESIDE
    arms: dict[str, list[dict]] = {a: [] for a in every}
    beside: dict[str, list[dict]] = {f"{a}@{s}": [] for a in every for s, _ in STRESSES}
    coverage = {a: {"eligible": [], "skipped": []} for a in every}
    why: Counter = Counter()
    exits: Counter = Counter()
    rolls_missed: Counter = Counter()
    stale = 0
    prior: dict[str, float | None] = {}
    for c in entries:
        rank = vix_rank(vix, c["entry"])
        gated = rank is not None and rank >= SPEC["vix_rank"]["min"]
        if rank is None:
            why["rule: no VIX rank"] += 1
        elif not gated:
            why["rule: VIX rank under the 50th percentile"] += 1
        if rank is not None:
            got = run_entry(c, chains, settlement)
            names = ARMS + ("noroll", "hold") if gated else ("below_gate",)
            where = "" if gated else "below gate: "
            if "skip" in got:
                why[f"{where}{got['skip']}"] += 1
                for a in names:
                    coverage[a]["eligible"].append(c["entry"])
                    coverage[a]["skipped"].append(c["entry"])
            elif "rule_skip" in got:
                why[f"{where}rule: {got['rule_skip']}"] += 1
            else:
                r = rate(c["entry"])
                if gated and "hold" not in got:
                    why["hold: no settlement price"] += 1
                for a in names:
                    if a not in got and a != "below_gate":
                        continue
                    h = got["skewed" if a == "below_gate" else a]
                    coverage[a]["eligible"].append(c["entry"])
                    arms[a].append(row(c, h, r))
                    for s, mult in STRESSES:
                        beside[f"{a}@{s}"].append(row(c, h, r, mult))
                    exits[f"{a}: {h['why']}"] += 1
                    if "settled_on" in h:
                        exits[f"{a}: settled on the {h['settled_on']}"] += 1
                    if h.get("rolled") and not h["rolled"]["done"]:
                        rolls_missed[a] += 1
                    stale += h.get("stale", 0)
                if gated:
                    v = volindex.before(vix, c["entry"], 1)
                    prior[c["entry"]] = v[-1] if v else None
        rep.advance("entries", key=SYMBOL, current=c["entry"])
    extra = {
        "coverage": {a: coverage[a] for a in ARMS},
        "noroll": arms["noroll"],
        "hold": arms["hold"],
        "below_gate": arms["below_gate"],
        "beside_arms": beside,
        "vix": prior,
        "skips": dict(why),
        "calendar_skips": doc.get("calendar_skips", {}),
        "exits": dict(exits),
        "rolls_not_made": dict(rolls_missed),
        "stale_marks": stale,
        "planned": len(doc["entries"]),
    }
    return common.Fills({a: arms[a] for a in ARMS}, extra=extra)


def _reported_rule() -> dict:
    return {k: v for k, v in RULE.items() if k != "coverage"}


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block on `skewed` by RULE with its `why`; beside it `noroll` (also paired
    against `skewed` by entry) and `below_gate` (other entries, never paired) on the kit's bars, the
    cost stresses, the VIX bands, and why entries were
    skipped."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": 165, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
    for name in BESIDE:
        rows = extra.get(name) or []
        if rows:
            side[name] = rows
    for name in ("noroll", "hold"):
        if extra.get(name):
            doc[f"skewed_less_{name}_return_on_risk"] = paired(arms.get("skewed", []), extra[name])
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side))
        doc["beside"] = {
            k: {x: y for x, y in v.items() if x in ("verdict", "why", "parts")}
            for k, v in own["arms"].items()
        }
    if "vix" in extra:
        doc["vix_bands"] = by_vix_band(arms.get("skewed", []), extra["vix"])
    for k in ("skips", "calendar_skips", "exits", "rolls_not_made", "stale_marks", "planned"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`)."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 165, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
