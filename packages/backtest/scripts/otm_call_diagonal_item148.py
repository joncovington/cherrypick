"""Item 148: item 144's out-of-the-money call diagonals, entered once both monthlies are listed, judged
one row per month.

The declaration is research/items/item148.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: item 144's names (`NAMES`) and each standard monthly cycle from 2020: the declared entry 30
  days or fewer before the front monthly, the close the session before it. One chain request per name,
  expiry and window: the front and the next monthly, each from the declared entry to the close.
- `study`: on each name and cycle, wait from the declared entry for the first session on which the
  vendor lists both the front and the next monthly (up to `listing_wait` sessions), then buy the next
  monthly's call nearest the arm's long delta and sell the front's nearest its short delta, closed the
  session before the front expiry. Every name's trade in a cycle sums into one row for that month,
  and the capital and delta bars judge those rows.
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

#: The kit's rule on each arm's month rows: capital and delta judged, the tail entry required by the kit
#: but not judged (`judge`). One run from 2020, no split: every month is read once.
RULE = {
    "t_bar": 2.0,
    "min_n": 60,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 148, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "coverage": {"max_skipped_share": 0.10},
}

#: The trades, declared (research/items/item148.md states each in words). Item 144's OTM arms, with the
#: owner's calls of 2026-12-14, before any read: the entry waits for both monthlies to be listed, the
#: unit judged is the month, no options and illiquid chains are rule skips, the tail bar is not judged.
SPEC = {
    "first_entry": "2020-01-02",
    "entry_days": 30,
    "listing_wait": 5,
    "arms": {
        "otm_35_15": {"long_delta": 0.35, "short_delta": 0.15},
        "otm_40_10": {"long_delta": 0.40, "short_delta": 0.10},
    },
    "long_band": [0.30, 0.40],
    "short_band": [0.10, 0.20],
    "max_debit_of_width": 0.75,
    # The tail bar is not judged (owner's call 2026-12-14): the kit's bootstrap needs 100 rows, more
    # months than the window holds, and read on the trades it is item 144's test again. It is reported
    # beside on the trades (`per_trade`).
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    "cost_stress": 1.5,
    "cost_reported": 2.0,
}
ARMS = tuple(SPEC["arms"])
#: A chain the store does not hold for the session: unpriced.
NOT_FETCHED = "not fetched"
#: No chain this session on a path the vendor answered whole: the expiry was not listed yet.
NOT_LISTED = "not listed"
#: A path the vendor answered with no chain at all: the name had no such options. A rule skip.
NO_OPTIONS = "no options"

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


def trading_days(start: str, through: str) -> list[str]:
    d, end, out = date.fromisoformat(start), date.fromisoformat(through), []
    while d <= end:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def cycles(today: date) -> list[dict]:
    """Each monthly cycle from `first_entry` that closes before `today`: the front and next monthlies,
    the declared entry and the close."""
    first = date.fromisoformat(SPEC["first_entry"])
    ms = [e.isoformat() for e in calendars.monthlies_between(first, today + timedelta(days=200))]
    out = []
    for e1, e2 in zip(ms, ms[1:], strict=False):
        c = {
            "front": e1,
            "next": e2,
            "entry": on_or_after(date.fromisoformat(e1) - timedelta(days=SPEC["entry_days"])),
            "close": before(e1),
        }
        if c["entry"] >= SPEC["first_entry"] and c["close"] < today.isoformat():
            out.append(c)
    return out


def plan_entries(names: list[str], today: date) -> dict:
    entries = [{"symbol": s, **c} for s in names for c in cycles(today)]
    reqs = []
    for c in entries:
        for e in (c["front"], c["next"]):
            reqs.append({"symbol": c["symbol"], "expiration": e, "start": c["entry"], "through": c["close"]})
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
    if chain in (NOT_FETCHED, NOT_LISTED, NO_OPTIONS):
        return chain
    if chain is None:
        return NOT_FETCHED
    if not meets_floor(chain):
        return "below floor"
    if chain.forward is None:
        return "no forward"
    return None


def call_at_delta(chain, target: float) -> dict | None:
    """The two-sided call whose delta is nearest `target`; the higher strike on a tie."""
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
    return {"right": q["right"], "strike": q["strike"], "qty": qty, "expiry": expiry, "q0": dict(q),
            "q": dict(q), "last": _mid(q)}  # fmt: skip


def value(legs: list[dict]) -> float:
    return sum(100.0 * lg["qty"] * lg["last"] for lg in legs)


def remark(lg: dict, chain) -> bool:
    """Move one leg to `chain`'s mid; False (kept its last) when unquoted."""
    q = (
        chain.by[lg["right"]].get(lg["strike"])
        if chain not in (None, NOT_FETCHED, NOT_LISTED, NO_OPTIONS)
        else None
    )
    if q is not None and common.two_sided(q):
        lg["last"], lg["q"] = _mid(q), dict(q)
        return True
    return False


def costs(symbol: str, legs: list[dict], quotes: str, closing: bool) -> float:
    sells = sum(1 for lg in legs if (lg["qty"] < 0) != closing)
    fee = (fees.ic_close_fee if closing else fees.ic_open_fee)(
        symbol, 1, legs=len(legs), sell_legs=sells, ndigits=4
    )
    return fee + fees.slippage_dollars([lg[quotes] for lg in legs], 1, {}, symbol=symbol)


# ------------------------------------------------------------------------------------------------
# Pure: the entry and the trade.


def entry_session(c: dict, chains) -> dict:
    """`{"day": session}` the trade opens on, `{"skip": why}` (unpriced) or `{"rule_skip": why}`. It
    waits, from the declared entry, over sessions before the close, only while the vendor answers the
    name without one of the two monthlies listed; any other missing chain is unpriced at once."""
    _, front_on = chains(c["symbol"], c["front"])
    _, next_on = chains(c["symbol"], c["next"])
    days = [s for s in trading_days(c["entry"], c["close"]) if s < c["close"]][: SPEC["listing_wait"] + 1]
    for s in days:
        f, n = front_on(s), next_on(s)
        if NOT_FETCHED in (f, n):
            return {"skip": NOT_FETCHED}
        if NO_OPTIONS in (f, n):
            return {"rule_skip": NO_OPTIONS}
        if NOT_LISTED not in (f, n):
            return {"day": s}
    return {"rule_skip": f"not listed within {SPEC['listing_wait']} sessions"}


def run_otm(c: dict, chains, arm: str) -> dict:
    """Long the next monthly's call nearest the arm's long delta, short the front's nearest its short
    delta, both inside their bands, the debit at most 75% of the width; closed the session before the
    front expiry."""
    o, a = SPEC, SPEC["arms"][arm]
    sym = c["symbol"]
    opened = entry_session(c, chains)
    if "day" not in opened:
        return opened
    day = opened["day"]
    _, front_on = chains(sym, c["front"])
    _, next_on = chains(sym, c["next"])
    f0, n0 = front_on(day), next_on(day)
    why = usable(f0) or usable(n0)
    if why == "below floor":
        return {"rule_skip": why}
    if why:
        return {"skip": why}
    lq, sq = call_at_delta(n0, a["long_delta"]), f0.nearest("C", a["short_delta"])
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
    n1 = next_on(c["close"])
    stale = (not remark(short, front_on(c["close"]))) + (not remark(long_leg, n1))
    cost += costs(sym, [long_leg, short], "q", True)
    return {
        "gross": value([long_leg, short]) - debit,
        "cost": cost,
        "bp": debit,
        "delta": 100.0 * (ld - sd),
        "fwd0": n0.forward,
        "fwd1": (n1.forward if n1 not in (None, NOT_FETCHED, NOT_LISTED, NO_OPTIONS) else None) or n0.forward,
        "stale": stale,
        "waited": len(trading_days(c["entry"], day)) - 1,
        "days": max(calendars.days_between(day, c["close"]), 1),
        "date": day,
        "width": width,
    }


def name_row(c: dict, a: dict, rate: float, mult: float = 1.0) -> dict:
    """One name's trade in a cycle, as the kit reads a row."""
    return {
        "date": a["date"],
        "symbol": c["symbol"],
        "cycle": c["front"],
        "entry": c["entry"],
        "net": round(a["gross"] - mult * a["cost"], 2),
        "bp": round(a["bp"], 2),
        "days": a["days"],
        "rate": rate,
        "financed": checks.financed_delta(a["delta"], a["fwd0"], a["fwd1"], a["bp"], rate, a["days"]),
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


#: Item 144's names, as its plan took them on 2026-12-13 (the options-tradable list that day, leveraged,
#: inverse and volatility funds left out): this item retests its arms on the same names.
NAMES = (
    "AAPL",
    "ABBV",
    "ABT",
    "ACN",
    "ADBE",
    "ADI",
    "AEM",
    "AMD",
    "AMZN",
    "APO",
    "ARM",
    "ASML",
    "AVGO",
    "AXP",
    "B",
    "BA",
    "BABA",
    "BAC",
    "BE",
    "BLK",
    "BMY",
    "BX",
    "CAT",
    "CCL",
    "CEG",
    "CMG",
    "COF",
    "COIN",
    "COP",
    "COST",
    "CRM",
    "CRWD",
    "CRWV",
    "CSCO",
    "CVX",
    "DDOG",
    "DELL",
    "DIS",
    "DKS",
    "DRAM",
    "EEM",
    "ETN",
    "EWZ",
    "EXPE",
    "FCX",
    "FTNT",
    "GDX",
    "GE",
    "GILD",
    "GLD",
    "GLW",
    "GOOG",
    "GOOGL",
    "HD",
    "HOOD",
    "HPE",
    "HYG",
    "IBIT",
    "IBM",
    "IEF",
    "INTC",
    "IONQ",
    "IWM",
    "JPM",
    "KLAC",
    "KO",
    "LLY",
    "LNG",
    "LOW",
    "LRCX",
    "LULU",
    "MCD",
    "META",
    "MO",
    "MRNA",
    "MRVL",
    "MS",
    "MSFT",
    "MSTR",
    "MU",
    "NBIS",
    "NEE",
    "NEM",
    "NFLX",
    "NKE",
    "NOW",
    "NVDA",
    "NVO",
    "OKTA",
    "ORCL",
    "OXY",
    "PANW",
    "PBR",
    "PEP",
    "PFE",
    "PG",
    "PLTR",
    "PM",
    "QCOM",
    "QQQ",
    "RBLX",
    "RBRK",
    "RCL",
    "RDDT",
    "RIVN",
    "RKLB",
    "RTX",
    "SAP",
    "SBUX",
    "SLB",
    "SLV",
    "SMCI",
    "SMH",
    "SNDK",
    "SNOW",
    "SOFI",
    "SPCX",
    "SPY",
    "T",
    "TER",
    "TGT",
    "TJX",
    "TLN",
    "TLT",
    "TSLA",
    "TSM",
    "TTWO",
    "TXN",
    "UAL",
    "UBER",
    "UNH",
    "URA",
    "USO",
    "V",
    "VLO",
    "VRT",
    "VST",
    "WBD",
    "WFC",
    "WMT",
    "WULF",
    "XBI",
    "XLE",
    "XLF",
    "XLP",
    "XLU",
    "XLV",
    "XOM",
    "ZM",
)


def pick_names() -> dict:
    return {
        "label": "item 144's names: the options-tradable list of 2026-12-13, hindsight",
        "names": list(NAMES),
    }


def requests() -> list[dict]:
    uni = pick_names()
    doc = {**plan_entries(uni["names"], date.today()), "universe": uni}
    write_text_atomic(common.out_dir(148) / "plan.json", json.dumps(doc))
    return doc["requests"]


def chain_reader(inputs, conn, tick=None):
    """`chains(symbol, expiry)` → (sessions, chain_on). `chain_on(s)` is the chain, or, when the store
    holds none that session, read from the declared path's own record (part of the study's `inputs`):
    `NOT_LISTED` on a path fetched whole (the vendor answered; this expiry was not in its answer yet),
    `NO_OPTIONS` on a path the vendor answered with nothing at all, `NOT_FETCHED` on a path refused or
    never fetched."""
    seen: dict[tuple, tuple] = {}
    status: dict[tuple, str | None] = {}

    def path_status(symbol: str, expiry: str, s: str) -> str | None:
        win = next(((a, b) for a, b in inputs.windows.get((symbol, expiry), []) if a <= s <= b), None)
        if win is None:
            return None
        key = (symbol, expiry, *win)
        if key not in status:
            got = conn.execute(
                "SELECT status FROM eod_chain_paths WHERE symbol = ? AND expiration = ? AND start = ? "
                "AND through = ?",
                key,
            ).fetchone()
            status[key] = got[0] if got else None
        return status[key]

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
                        st = path_status(symbol, expiry, s)
                        ch = {"complete": NOT_LISTED, "empty": NO_OPTIONS}.get(st, NOT_FETCHED)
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
    """Count one cycle per name and month (`cycles`, split by name) as it is replayed; the model rows
    are months, each name's trade kept beside them."""
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    declared = {(s, e) for s, e, _, _ in inputs.keys}
    entries = [
        c for c in doc["entries"] if all((c["symbol"], e) in declared for e in (c["front"], c["next"]))
    ]
    rate = common.rate_reader(10)
    chains = chain_reader(inputs, conn, lambda s: rep.at("cycles", s))
    rep.split("cycles", [c["symbol"] for c in entries], unit="cycles")
    per_name: dict[str, list[dict]] = {a: [] for a in ARMS}
    beside: dict[str, list[dict]] = {f"{a}@{s}": [] for a in ARMS for s, _ in STRESSES}
    coverage = {a: {"eligible": [], "skipped": []} for a in ARMS}
    why: Counter = Counter()
    waited: Counter = Counter()
    stale = 0
    for c in entries:
        for a in ARMS:
            got = run_otm(c, chains, a)
            if "rule_skip" in got:
                why[f"{a}: {got['rule_skip']}"] += 1
                continue
            coverage[a]["eligible"].append(c["entry"])
            if "skip" in got:
                coverage[a]["skipped"].append(c["entry"])
                why[f"{a}: {got['skip']}"] += 1
                continue
            r = rate(got["date"])
            per_name[a].append(name_row(c, got, r))
            for s, mult in STRESSES:
                beside[f"{a}@{s}"].append(name_row(c, got, r, mult))
            waited[f"{a}: {got['waited']}"] += 1
            stale += got["stale"]
        rep.advance("cycles", key=c["symbol"], current=c["entry"])
    extra = {
        "coverage": coverage,
        "per_name": per_name,
        "beside_arms": {k: month_rows(v) for k, v in beside.items()},
        "skips": dict(why),
        "waited": dict(waited),
        "stale_marks": stale,
        "planned": len(doc["entries"]),
        "names": len(doc.get("universe", {}).get("names", [])),
    }
    return common.Fills({a: month_rows(rows) for a, rows in per_name.items()}, extra=extra)


def report(rows: list[dict]) -> dict:
    bp = sum(r["bp"] for r in rows)
    return {
        "months": len(rows),
        "trades": sum(r.get("names", 1) for r in rows),
        "return_on_risk": round(sum(r["net"] for r in rows) / bp, 4) if bp else None,
    }


def _reported_rule(min_n: int | None = None) -> dict:
    out = {k: v for k, v in RULE.items() if k != "coverage"}
    return out if min_n is None else {**out, "min_n": min_n}


def name_split(block: dict, per_name: dict[str, list[dict]]) -> dict:
    """B9: each arm's verdict on each name half's month rows; an arm that passes whole and fails a half
    is a fail."""
    halves: dict[str, dict] = {}
    for a, rows in per_name.items():
        parts = {
            i: month_rows([r for r in rows if core_robustness.name_half(r.get("symbol") or "") == i])
            for i in (0, 1)
        }
        got = judge({f"half_{i}": p for i, p in parts.items()}, {})
        halves[a] = {k: v["verdict"] for k, v in got["arms"].items()}
        arm = block["arms"].get(a)
        if arm and arm["verdict"] == "pass" and any(v != "pass" for v in halves[a].values()):
            arm["verdict"] = "fail"
            arm["why"] = "passed whole, not in both name halves: " + ", ".join(
                f"{k} {v}" for k, v in halves[a].items()
            )
            block["verdict"][a] = "fail"
    return halves


def _excess(rows: list[dict]) -> list[float]:
    return [r["net"] - checks.bill_on(r["bp"], r["rate"], r["days"]) for r in rows]


def judge(arms: dict[str, list[dict]], coverage: dict) -> dict:
    """The kit's block by RULE on the month rows with the tail bar set aside, not judged (the owner's
    call), and the arm's word made again from the capital and delta bars, the coverage floor applied as
    the kit applies it: a fail stands, anything else with too many eligible cycles unpriced is no
    verdict."""
    coverage = {a: coverage.get(a) or {"eligible": [], "skipped": []} for a in arms}
    block = kit_rule.evaluate(RULE, arms, coverage=coverage)
    share = RULE["coverage"]["max_skipped_share"]
    for a, arm in block["arms"].items():
        part = arm["parts"][0]
        bars = part["bars"]
        word = checks.verdict(bars["capital"], {"verdict": checks.NOT_APPLICABLE}, bars["delta"])
        word["bars"]["tail"] = {"verdict": checks.NOT_APPLICABLE, "why": "not judged: the owner's call"}
        eligible, skipped = len(coverage[a]["eligible"]), len(coverage[a]["skipped"])
        extra = {}
        if word["verdict"] != checks.FAIL and eligible and skipped / eligible > share:
            word["verdict"], extra = checks.NO_VERDICT, {"why": kit_rule.UNPRICED}
        part.pop("why", None)
        part.update({**word, **extra})
        arm["verdict"] = block["verdict"][a] = word["verdict"]
    return block


def _kept(arm: dict) -> dict:
    return {x: y for x, y in arm.items() if x in ("verdict", "why", "parts")}


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block by RULE on the month rows, the name-half check, and beside it the cost
    stresses, the per-trade bars item 144 read, the smallest detectable month mean, the skips and the
    entry waits."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    per_name = extra.get("per_name") or {}
    block = study_run.with_reasons(judge(arms, coverage))
    doc = {"licence": common.LICENSE, "item": 148, **block}
    doc["name_halves"] = name_split(block, per_name) if per_name else {}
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
    trade_level = {a: rows for a, rows in per_name.items() if rows}
    if trade_level:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(100), trade_level))
        doc["per_trade"] = {
            a: {x: y for x, y in v.items() if x in ("verdict", "why", "parts")}
            for a, v in own["arms"].items()
        }
    doc["mde"] = {
        a: core_robustness.planned_mde(_excess(rows), len(rows)) if len(rows) > 1 else None
        for a, rows in arms.items()
    }
    for k in ("skips", "waited", "stale_marks", "planned", "names"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 148, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
