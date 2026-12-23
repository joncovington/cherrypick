"""Item 170: a PMCC on liquid equity ETFs entered only on a daily RSI dip below 30, against it every month.

The declaration is research/items/item170.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

- `plan`: each fund's daily closes (item 26's bars), the RSI(14) crosses below 30 (re-armed above 40)
  and the monthly entries 45 days or fewer before each standard monthly; for each entry, the long
  monthly 150-210 days out and every monthly a short could be sold on until the long is 60 days from
  expiry. One chain request per expiry and window.
- `study`: each entry's PMCC (long the call nearest 84 delta, short the call nearest 39 delta 21-45
  days out, the short rolled at 7 days or past 70 delta, the whole closed at half the debit in profit
  or when the long is 60 days out), at most three open per fund and arm. The RSI arm is judged by the declared
  RULE and must also beat the monthly arm on annualised return on buying power; the monthly arm, the
  fund's shares held over the RSI arm's own days and each fund's own result are reported beside.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter
from datetime import date, timedelta

from cherrypick.core import calendar as cal
from cherrypick.core import fees, home, indicators, legbars
from cherrypick.core import progress as core_progress
from cherrypick.core import robustness as core_robustness
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import calendars, chainsource, checks, cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars on the RSI arm's positions. One run, no split: every position is read once.
RULE = {
    "t_bar": 2.0,
    "min_n": 40,
    "holdout_min_n": 40,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 170, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "coverage": {"max_skipped_share": 0.10},
}

#: The trades, declared (research/items/item170.md states each in words).
SPEC = {
    # The equity ETFs on the options-tradable list with item 26 daily bars from before 2013.
    "names": ["EEM", "EWZ", "GDX", "IWM", "KRE", "QQQ", "SOXX", "SPY", "XBI", "XLE", "XLF", "XLP"],
    "left_out": {"KWEB": "no daily bars", "SMH": "no daily bars", "URA": "no daily bars"},
    "first_entry": "2013-01-02",
    "rsi_n": 14,
    "rsi_entry": 30.0,
    "rsi_rearm": 40.0,
    "monthly_entry_days": 45,
    "max_open": 3,
    "long_delta": 0.84,
    "long_dte": [150, 210],
    "long_target_dte": 180,
    "short_delta": 0.39,
    "short_dte": [21, 45],
    "roll_dte": 7,
    "roll_delta": 0.70,
    "exit_long_dte": 60,
    "take_profit": 0.5,
    "floor": {"min_two_sided": 0.60, "min_strikes": 15},
    "cost_stress": 1.5,
    "cost_reported": 2.0,
    "share_slippage": 0.01,
}
JUDGED = "rsi_pmcc"
ARMS = ("rsi_pmcc", "monthly_pmcc")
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
# Pure: the calendar and the signal.


def on_or_after(d: date) -> str:
    while not cal.is_trading_day(d):
        d += timedelta(days=1)
    return d.isoformat()


def on_or_before(d: date) -> str:
    while not cal.is_trading_day(d):
        d -= timedelta(days=1)
    return d.isoformat()


def dte(session: str, expiry: str) -> int:
    return calendars.days_between(session, expiry)


def rsi_entries(closes: dict[str, float]) -> list[str]:
    """Sessions where RSI(14) on the closes crosses below 30, from `first_entry`; after one, no other
    until RSI has closed above 40."""
    days = sorted(closes)
    r = indicators.rsi([closes[d] for d in days], SPEC["rsi_n"])
    out, armed = [], True
    for i in range(1, len(days)):
        if r[i] is None or r[i - 1] is None:
            continue
        if r[i] > SPEC["rsi_rearm"]:
            armed = True
        if armed and r[i] < SPEC["rsi_entry"] <= r[i - 1]:
            armed = False
            if days[i] >= SPEC["first_entry"]:
                out.append(days[i])
    return out


def monthly_entries(first: str, last: str) -> list[str]:
    """The first session 45 days or fewer before each standard monthly, from `first` through `last`."""
    lo, hi = date.fromisoformat(first), date.fromisoformat(last)
    ms = calendars.monthlies_between(lo, hi + timedelta(days=60))
    out = [on_or_after(m - timedelta(days=SPEC["monthly_entry_days"])) for m in ms]
    return sorted({e for e in out if first <= e <= last})


_MONTHLIES: list[str] = []


def monthlies() -> list[str]:
    if not _MONTHLIES:
        first = date.fromisoformat(SPEC["first_entry"]) - timedelta(days=60)
        _MONTHLIES.extend(
            m.isoformat() for m in calendars.monthlies_between(first, date.today() + timedelta(days=400))
        )
    return _MONTHLIES


def pick_expiry(session: str, window: list[int], target: int | None = None, before: str | None = None):
    """The standard monthly `window` days out from `session` (nearest `target`, else the nearest),
    expiring before `before` when given; None when the window holds none."""
    got = [
        m for m in monthlies()
        if window[0] <= dte(session, m) <= window[1] and (before is None or m < before)
    ]  # fmt: skip
    if not got:
        return None
    t = window[0] if target is None else target
    return min(got, key=lambda m: (abs(dte(session, m) - t), m))


def horizon(long_expiry: str) -> str:
    """The session the whole position is closed by: the long 60 days from expiry."""
    return on_or_before(date.fromisoformat(long_expiry) - timedelta(days=SPEC["exit_long_dte"]))


def position_requests(symbol: str, entry: str) -> list[dict]:
    """The chain paths one entry can read: the long from entry to its horizon, and every monthly a
    short could be held on in that span, from 45 days before it (or the entry) to the session before
    its expiry or the horizon."""
    long_e = pick_expiry(entry, SPEC["long_dte"], SPEC["long_target_dte"])
    if long_e is None:
        return []
    h = horizon(long_e)
    out = [{"symbol": symbol, "expiration": long_e, "start": entry, "through": h}]
    for m in monthlies():
        if m >= long_e or dte(entry, m) < SPEC["short_dte"][0]:
            continue
        start = max(entry, on_or_after(date.fromisoformat(m) - timedelta(days=SPEC["short_dte"][1])))
        through = min(on_or_before(date.fromisoformat(m) - timedelta(days=1)), h)
        if start <= through:
            out.append({"symbol": symbol, "expiration": m, "start": start, "through": through})
    return out


def plan_entries(closes: dict[str, dict[str, float]]) -> dict:
    """Each fund's entries per arm as [symbol, session], its last close, and the requests."""
    arms: dict[str, list[list[str]]] = {a: [] for a in ARMS}
    last = {}
    for sym, cl in sorted(closes.items()):
        if not cl:
            continue
        last[sym] = max(cl)
        arms["rsi_pmcc"] += [[sym, e] for e in rsi_entries(cl)]
        arms["monthly_pmcc"] += [[sym, e] for e in monthly_entries(SPEC["first_entry"], last[sym])]
    reqs, seen = [], set()
    for rows in arms.values():
        for sym, e in rows:
            for r in position_requests(sym, e):
                key = (sym, r["expiration"], r["start"], r["through"])
                if key not in seen:
                    seen.add(key)
                    reqs.append(r)
    return {"spec": SPEC, "entries": arms, "last_close": last, "requests": reqs}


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


def call_at_delta(chain, target: float, min_strike: float | None = None) -> dict | None:
    """The two-sided call, in or out of the money, whose delta is nearest `target`, at or above
    `min_strike` when given; the higher strike on a tie."""
    best = None
    for k in sorted(chain.by["C"], reverse=True):
        if min_strike is not None and k < min_strike:
            continue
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
    return {"right": "C", "strike": q["strike"], "qty": qty, "expiry": expiry, "q0": dict(q), "q": dict(q),
            "last": _mid(q)}  # fmt: skip


def value(legs: list[dict]) -> float:
    return sum(100.0 * lg["qty"] * lg["last"] for lg in legs)


def remark(lg: dict, chain) -> bool:
    """Move one leg to `chain`'s mid; False (kept its last) when unquoted."""
    q = chain.by["C"].get(lg["strike"]) if chain not in (None, NOT_FETCHED) else None
    if q is not None and common.two_sided(q):
        lg["last"], lg["q"] = _mid(q), dict(q)
        return True
    return False


def costs(sym: str, legs: list[dict], quotes: str, closing: bool) -> float:
    if not legs:
        return 0.0
    sells = sum(1 for lg in legs if (lg["qty"] < 0) != closing)
    fee = (fees.ic_close_fee if closing else fees.ic_open_fee)(
        sym, 1, legs=len(legs), sell_legs=sells, ndigits=4
    )
    return fee + fees.slippage_dollars([lg[quotes] for lg in legs], 1, {}, symbol=sym)


def sell_short(sym: str, session: str, chain_for, long_leg: dict):
    """The short to sell on `session`: the monthly 21-45 days out expiring before the long, its call
    nearest 39 delta at or above the long's strike. (leg, None) or (None, why)."""
    m = pick_expiry(session, SPEC["short_dte"], before=long_leg["expiry"])
    if m is None:
        return None, "no monthly 21-45 days out"
    ch = chain_for(sym, m)(session)
    why = usable(ch)
    if why:
        return None, why
    q = call_at_delta(ch, SPEC["short_delta"], min_strike=long_leg["strike"])
    if q is None:
        return None, "no short call"
    return leg(q, -1, m), None


# ------------------------------------------------------------------------------------------------
# Pure: one position.


def run_position(sym: str, entry: str, chain_for, last_session: str) -> dict:
    """Open on `entry`, mark each session, roll the short, close at the take-profit or the horizon.
    `chain_for(symbol, expiry)` → `session -> chain`. A position open at `last_session` is marked there and
    pays no close."""
    long_e = pick_expiry(entry, SPEC["long_dte"], SPEC["long_target_dte"])
    if long_e is None:
        return {"rule_skip": "no monthly 150-210 days out"}
    if pick_expiry(entry, SPEC["short_dte"], before=long_e) is None:
        return {"rule_skip": "no monthly 21-45 days out"}
    l0 = chain_for(sym, long_e)(entry)
    why = usable(l0)
    if why:
        return {"skip": why}
    lq = call_at_delta(l0, SPEC["long_delta"])
    if lq is None:
        return {"skip": "no long call"}
    long_leg = leg(lq, +1, long_e)
    short, why = sell_short(sym, entry, chain_for, long_leg)
    if short is None:
        return {"skip": why}
    debit = value([long_leg, short])
    if debit <= 0:
        return {"rule_skip": "no debit"}
    s0 = chain_for(sym, short["expiry"])(entry)
    delta = 100.0 * ((l0.delta(lq) or 0.0) - (s0.delta(short["q0"]) or 0.0))
    cost = costs(sym, [long_leg, short], "q0", False)
    cash, stale, rolls, refused = -debit, 0, 0, 0
    h = horizon(long_e)
    end = min(h, last_session)
    exit_, why = entry, "last stored session"
    d = date.fromisoformat(entry) + timedelta(days=1)
    while d.isoformat() <= end:
        s = d.isoformat()
        d += timedelta(days=1)
        if not cal.is_trading_day(date.fromisoformat(s)):
            continue
        exit_ = s
        legs = [long_leg] + ([short] if short else [])
        stale += sum(not remark(lg, chain_for(sym, lg["expiry"])(s)) for lg in legs) > 0
        if cash + value(legs) >= SPEC["take_profit"] * debit:
            why = "take profit"
            break
        if s >= h:
            why = "long 60 days out"
            break
        if short is not None:
            sch = chain_for(sym, short["expiry"])(s)
            sd = sch.delta(short["q"]) if sch not in (None, NOT_FETCHED) and sch.forward else None
            if dte(s, short["expiry"]) <= SPEC["roll_dte"] or (sd is not None and sd > SPEC["roll_delta"]):
                cash -= 100.0 * short["last"]
                cost += costs(sym, [short], "q", True)
                short, rolls = None, rolls + 1
        if short is None:
            short, _ = sell_short(sym, s, chain_for, long_leg)
            if short is None:
                refused += 1
            else:
                cash += 100.0 * short["last"]
                cost += costs(sym, [short], "q0", False)
    legs = [long_leg] + ([short] if short else [])
    cash += value(legs)
    if why != "last stored session":
        cost += costs(sym, legs, "q", True)
    l1 = chain_for(sym, long_e)(exit_)
    return {
        "gross": cash,
        "cost": cost,
        "bp": debit,
        "delta": delta,
        "fwd0": l0.forward,
        "fwd1": (l1.forward if l1 not in (None, NOT_FETCHED) else None) or l0.forward,
        "exit": exit_,
        "why": why,
        "rolls": rolls,
        "no_short_sessions": refused,
        "stale": stale,
        "days": max(calendars.days_between(entry, exit_), 1),
        "date": entry,
        "symbol": sym,
    }


def cap_open(results: list[dict]) -> tuple[list[dict], int]:
    """Positions taken in entry order while fewer than `max_open` of the same fund are open; the count
    turned away."""
    kept, turned = [], 0
    for r in sorted(results, key=lambda x: (x["date"], x.get("symbol") or "")):
        same = [k for k in kept if k.get("symbol") == r.get("symbol")]
        if sum(1 for k in same if k["date"] <= r["date"] < k["exit"]) >= SPEC["max_open"]:
            turned += 1
            continue
        kept.append(r)
    return kept, turned


def row(a: dict, rate: float, mult: float = 1.0) -> dict:
    return {
        "date": a["date"],
        "symbol": a["symbol"],
        "exit": a["exit"],
        "net": round(a["gross"] - mult * a["cost"], 2),
        "bp": round(a["bp"], 2),
        "days": a["days"],
        "rate": rate,
        "financed": checks.financed_delta(a["delta"], a["fwd0"], a["fwd1"], a["bp"], rate, a["days"]),
        "why": a["why"],
    }


def share_row(sym: str, entry: str, exit_: str, closes: dict[str, float], rate: float) -> dict | None:
    """100 shares of the fund bought at the entry's close and sold at the exit's: fees from `core.fees`,
    a cent a share of slippage each way, no dividends."""
    c0, c1 = closes.get(entry), closes.get(exit_)
    if c0 is None or c1 is None:
        return None
    cost = (
        fees.stock_trade_fee(100, c0, side="buy")
        + fees.stock_trade_fee(100, c1, side="sell")
        + 2 * 100 * SPEC["share_slippage"]
    )
    days = max(calendars.days_between(entry, exit_), 1)
    bp = 100.0 * c0
    return {
        "date": entry, "symbol": sym, "exit": exit_, "net": round(100.0 * (c1 - c0) - cost, 2),
        "bp": round(bp, 2), "days": days, "rate": rate,
        "financed": checks.financed_delta(100.0, c0, c1, bp, rate, days), "why": "held the RSI arm's days",
    }  # fmt: skip


def annualised(rows: list[dict]) -> float | None:
    """Net over buying power held a year: the sum of net over the sum of buying power times years held."""
    held = sum(r["bp"] * r["days"] / 365.0 for r in rows)
    return round(sum(r["net"] for r in rows) / held, 4) if held else None


# ------------------------------------------------------------------------------------------------
# The plan and the study.


def daily_closes(symbol: str) -> dict[str, float]:
    """Item 26's daily series: the broker's close unless missing or over 1% from Yahoo's."""
    db = home.home() / "data" / "research" / "item26" / "bars.db"
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:

        def load(source: str) -> dict[str, float]:
            return {
                d[:10]: c
                for d, c in conn.execute(
                    "SELECT start, close FROM bars WHERE symbol = ? AND source = ? AND interval = '1d'",
                    (symbol, source),
                )
                if c is not None
            }

        broker, yahoo = load("broker"), load("yahoo")
    finally:
        conn.close()
    out = {}
    for d in sorted(set(broker) | set(yahoo)):
        b, y = broker.get(d), yahoo.get(d)
        out[d] = b if b is not None and (y is None or abs(b / y - 1) <= 0.01) else y
    return out


def requests() -> list[dict]:
    closes = {s: daily_closes(s) for s in SPEC["names"]}
    doc = plan_entries(closes)
    write_text_atomic(common.out_dir(170) / "plan.json", json.dumps({**doc, "closes": closes}))
    return doc["requests"]


def chain_reader(inputs, conn, tick=None):
    seen: dict[tuple, object] = {}

    def chain_for(sym: str, expiry: str):
        if (sym, expiry) not in seen:
            cache: dict[str, object] = {}

            def chain_on(s: str, sym=sym, expiry=expiry, cache=cache):
                if s not in cache:
                    if tick is not None:
                        tick(s)
                    try:
                        ch = inputs.chain(conn, sym, s, expiry)
                    except KeyError:
                        ch = NOT_FETCHED
                    if ch is None:
                        st = conn.execute(
                            "SELECT status FROM eod_chain_paths WHERE symbol = ? AND expiration = ?",
                            (sym, expiry),
                        ).fetchone()
                        ch = None if st and st[0] == "empty" else NOT_FETCHED
                    cache[s] = ch
                return cache[s]

            seen[(sym, expiry)] = chain_on
        return seen[(sym, expiry)]

    return chain_for


STRESSES = (
    (f"costs x{SPEC['cost_stress']}", SPEC["cost_stress"]),
    (f"costs x{SPEC['cost_reported']}", SPEC["cost_reported"]),
)


def trades(inputs, conn, rep: core_progress.Reporter) -> common.Fills:
    doc = json.loads((inputs.file.parent / "plan.json").read_text(encoding="utf-8"))
    closes = doc.get("closes") or {}
    declared = {(s, e) for s, e, _, _ in inputs.keys}
    rate = common.rate_reader(10)
    chain_for = chain_reader(inputs, conn, lambda s: rep.at("entries", s))
    todo = [(a, sym, e) for a in ARMS for sym, e in doc["entries"][a]]
    rep.split("entries", [sym for _, sym, _ in todo], unit="entries")
    arms: dict[str, list[dict]] = {a: [] for a in ARMS}
    beside: dict[str, list[dict]] = {f"{a}@{s}": [] for a in ARMS for s, _ in STRESSES}
    coverage = {a: {"eligible": [], "skipped": []} for a in ARMS}
    why: Counter = Counter()
    exits: Counter = Counter()
    got_by_arm: dict[str, list[dict]] = {a: [] for a in ARMS}
    for a, sym, e in todo:
        reqs = position_requests(sym, e)
        if reqs and all((sym, r["expiration"]) in declared for r in reqs):
            got = run_position(sym, e, chain_for, doc["last_close"][sym])
        else:
            got = {"skip": NOT_FETCHED}
        if "rule_skip" in got:
            why[f"{a}: {got['rule_skip']}"] += 1
        else:
            coverage[a]["eligible"].append(e)
            if "skip" in got:
                coverage[a]["skipped"].append(e)
                why[f"{a}: {got['skip']}"] += 1
            else:
                got_by_arm[a].append(got)
        rep.advance("entries", key=sym, current=e)
    turned: dict[str, int] = {}
    rolls: dict[str, int] = {}
    for a in ARMS:
        kept, turned[a] = cap_open(got_by_arm[a])
        rolls[a] = sum(g["rolls"] for g in kept)
        for g in kept:
            r = rate(g["date"])
            arms[a].append(row(g, r))
            for s, mult in STRESSES:
                beside[f"{a}@{s}"].append(row(g, r, mult))
            exits[f"{a}: {g['why']}"] += 1
    shares = [
        x for r in arms[JUDGED]
        if (x := share_row(r["symbol"], r["date"], r["exit"], closes.get(r["symbol"]) or {}, r["rate"]))
    ]  # fmt: skip
    extra = {
        "coverage": coverage,
        "monthly_pmcc": arms.pop("monthly_pmcc"),
        "shares": shares,
        "beside_arms": beside,
        "skips": dict(why),
        "exits": dict(exits),
        "turned_away_at_max_open": turned,
        "short_rolls": rolls,
        "planned": {a: len(doc["entries"][a]) for a in ARMS},
    }
    return common.Fills(arms, extra=extra)


def report(rows: list[dict]) -> dict:
    return {
        "n": len(rows),
        "closed": dict(Counter(r.get("why", "") for r in rows)),
        "return_on_risk": round(sum(r["net"] for r in rows) / sum(r["bp"] for r in rows), 4)
        if rows
        else None,
        "annualised_return_on_buying_power": annualised(rows),
    }


def _reported_rule() -> dict:
    return {k: v for k, v in RULE.items() if k != "coverage"}


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block on the RSI arm by RULE, then the declared second bar: a pass must also
    beat the monthly arm on annualised return on buying power. Beside it: the monthly arm and the
    shares under the kit's bars (never judged), the cost stresses, skips, exits and rolls."""
    extra = extra or {}
    judged = {JUDGED: arms.get(JUDGED, [])}
    cov = (extra.get("coverage") or {}).get(JUDGED) or {
        "eligible": [r["date"] for r in judged[JUDGED]],
        "skipped": [],
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, judged, coverage={JUDGED: cov}))
    doc = {"licence": common.LICENSE, "item": 170, **block}
    monthly = extra.get("monthly_pmcc") or []
    mine, theirs = annualised(judged[JUDGED]), annualised(monthly)
    beats = mine is not None and theirs is not None and mine > theirs
    doc["rsi_against_monthly"] = {"rsi_pmcc": mine, "monthly_pmcc": theirs, "beats": beats}
    arm = block["arms"].get(JUDGED)
    if arm and arm["verdict"] == "pass" and not beats:
        arm["verdict"] = "fail"
        arm["why"] = (
            "passed the three bars, but not above the monthly PMCC on annualised return on buying power"
        )
        block["verdict"][JUDGED] = "fail"
    doc["verdict"], doc["arms"] = block["verdict"], block["arms"]
    doc["reported"] = study_run.reported_beside(block, judged, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, judged, RULE["splits"])
    side = {k: v for k, v in (extra.get("beside_arms") or {}).items() if v}
    if monthly:
        side["monthly_pmcc"] = monthly
    if extra.get("shares"):
        side["shares_on_rsi_days"] = extra["shares"]
    if side:
        own = study_run.with_reasons(kit_rule.evaluate(_reported_rule(), side))
        doc["beside"] = {
            k: {**{x: y for x, y in v.items() if x in ("verdict", "why", "parts")}, "report": report(side[k])}
            for k, v in own["arms"].items()
        }
    rows = judged[JUDGED]
    doc["by_name"] = {
        s: report([r for r in rows if r.get("symbol") == s]) for s in sorted({r.get("symbol") for r in rows})
    }
    halves = {
        f"half_{i}": [r for r in rows if core_robustness.name_half(r.get("symbol") or "") == i]
        for i in (0, 1)
    }
    if any(halves.values()):
        got = kit_rule.evaluate(_reported_rule(), {k: v for k, v in halves.items() if v})
        doc["name_halves"] = {k: v["verdict"] for k, v in got["arms"].items()}
    for k in ("skips", "exits", "turned_away_at_max_open", "short_rolls", "planned"):
        if k in extra:
            doc[k] = extra[k]
    return doc


def main(argv: list[str] | None = None) -> int:
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 170, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
