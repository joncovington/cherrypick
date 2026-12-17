"""Item 164: a weekly SPY put credit spread with a put calendar at its short strike: does it pay?

The declaration is research/items/item164.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

Each week, at the close of its first full session, one $5-wide SPY put credit spread on that week's
last expiry, held to expiry, in two arms by where the short strike sits:

- `2to1`: the short whose mid credit is nearest a third of the width (the user's 2:1 rule);
- `d20`: the short nearest -0.20 delta.

Each arm is read alone and with a put calendar at its short strike opened beside it (sell that week's
put, buy the same strike on the standard monthly 21 to 56 days out, nearest 35), closed at the week's
expiry. Judged as item 137 judged its hedge, on each arm's pair:

- **tail:** `tail_ratio`, the hedged book's expected shortfall at 5% of weekly net over its mean
  dollars at risk, over the same for the spread alone, at most 0.80, with log `tail_ratio` under zero
  at t >= 2 by a stationary block bootstrap over weeks, Holm across the two arms;
- **cost:** the hedged book's weekly net less the bill on its dollars at risk passes the kit's capital
  check at t >= 2.

- `plan`: the SPY paths each week reads (`{results}/path_requests.json`), the schedule beside it.
- `study`: every week's spread and calendar, both books per arm, the verdict (`{results}/results.json`).
"""

from __future__ import annotations

import json
import math
import random
import statistics
import sys
from datetime import date, timedelta

from cherrypick.core import calendar as cal
from cherrypick.core import fees, stats, studyresult
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic
from cherrypick.core.stats import stationary_indices

from cherrypick.backtest.study import calendars as kc
from cherrypick.backtest.study import chainsource, checks, cli, common
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study.chains import _mid
from cherrypick.backtest.study.inputs import Undeclared

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. Not the kit's three bars (this
#: judges a hedge on a book, as items 109 and 137 did), so the script writes each arm's word itself.
FORECAST_RULE = {
    "kind": "hedge_tail",
    "statistic": "tail_ratio",
    "tail_share": 0.05,
    "max_ratio": 0.80,
    "t_bar": 2.0,
    "holm": {"alpha": 0.05},
    "capital_t_bar": 2.0,
    "min_n": 100,
    "min_max_losses": 3,
    "max_unpriced_share": 0.10,
    "max_unhedged_share": 0.10,
    "block_weeks": 4,
    "resamples": 10_000,
    "seed": 164,
    "splits": [],
}

#: The trade, as the declaration states it in words.
SPEC = {
    "symbol": "SPY",
    "first_session": "2020-01-02",
    "smoke_through": "2020-03-31",
    "width": 5.0,
    "credit_share": 1 / 3,  # 2to1: the credit nearest a third of the width
    "short_delta": 0.20,  # d20
    "back_days": (21, 56),  # 35 days wide, so every week has one
    "back_target": 35,
    "stress_fill_frac": 0.25,
    "cost_reported": (1.5, 2.0),
    "min_two_sided": 0.60,
    "min_strikes": 15,
}

ARMS = ("2to1", "d20")
PASS, FAIL, NO_VERDICT = studyresult.WORDS
RATE_STALE_DAYS = 10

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


def hedged(arm: str) -> str:
    return f"{arm}+cal"


# --------------------------------------------------------------------------- pure: the schedule


def week_expiry(monday: date) -> date | None:
    """The week's last trading day (Friday, or the day before a Friday holiday)."""
    d = monday + timedelta(days=4)
    while d >= monday and not cal.is_trading_day(d):
        d -= timedelta(days=1)
    return d if d >= monday else None


def week_entry(monday: date, expiry: date) -> date | None:
    """The week's first full session before its expiry (a holiday or an early close skipped)."""
    d = monday
    while d < expiry:
        if cal.is_trading_day(d) and not cal.is_early_close(d):
            return d
        d += timedelta(days=1)
    return None


def back_expiry(entry: date) -> date | None:
    """The standard monthly 21 to 56 days after `entry`, the nearest 35 (the earlier on a tie)."""
    lo, hi = SPEC["back_days"]
    ok = [m for m in kc.monthlies_between(entry, entry + timedelta(days=hi)) if lo <= (m - entry).days <= hi]
    return min(ok, key=lambda m: (abs((m - entry).days - SPEC["back_target"]), m)) if ok else None


def schedule(first: date, last: date) -> list[dict]:
    """Every week from `first`'s week whose expiry is on or before `last`: its entry, front expiry
    and back monthly. A week with no full session before its expiry has no trade."""
    out = []
    monday = first - timedelta(days=first.weekday())
    while monday <= last:
        x = week_expiry(monday)
        e = week_entry(monday, x) if x else None
        if x and e and first <= e and x <= last:
            b = back_expiry(e)
            if b is not None:
                out.append({"entry": e.isoformat(), "expiry": x.isoformat(), "back": b.isoformat()})
        monday += timedelta(days=7)
    return out


# --------------------------------------------------------------------------- pure: the legs


def meets_floor(chain) -> bool:
    """`storequality`'s floor on one chain: 60% of its quotes two-sided and 15 strikes a side."""
    qs = [q for side in chain.by.values() for q in side.values()]
    if not qs:
        return False
    two = sum(1 for q in qs if common.two_sided(q)) / len(qs)
    return two >= SPEC["min_two_sided"] and min(len(chain.by["C"]), len(chain.by["P"])) >= SPEC["min_strikes"]


def _pair(chain, short_k: float) -> tuple[dict, dict] | None:
    s, lo = chain.by["P"].get(short_k), chain.by["P"].get(short_k - SPEC["width"])
    if common.two_sided(s) and common.two_sided(lo):
        return s, lo
    return None


def spread_of(chain, arm: str) -> dict:
    """The arm's spread on the week's entry chain, or {"skip": why}: the short put and the put $5
    below it, both two-sided, the short out of the money."""
    if chain is None:
        return {"skip": "no chain"}
    if not meets_floor(chain):
        return {"skip": "below the coverage floor"}
    if chain.forward is None:
        return {"skip": "no forward"}
    if arm == "d20":
        q = chain.nearest("P", SPEC["short_delta"])
        pair = _pair(chain, q["strike"]) if q else None
    else:
        target = SPEC["credit_share"] * SPEC["width"]
        best = None
        for q in chain.otm("P"):
            p = _pair(chain, q["strike"])
            if p is None:
                continue
            gap = abs(_mid(p[0]) - _mid(p[1]) - target)
            if best is None or gap < best[0]:  # nearer the money first, so it wins a tie
                best = (gap, p)
        pair = best[1] if best else None
    if pair is None:
        return {"skip": "no spread"}
    credit = _mid(pair[0]) - _mid(pair[1])
    if credit <= 0:
        return {"skip": "no credit"}
    return {"short": pair[0]["strike"], "long": pair[1]["strike"], "credit": credit, "quotes": list(pair)}


def put_value(strike: float, spot: float) -> float:
    return max(strike - spot, 0.0)


def costs(
    quotes: list[dict], *, opening: bool, sell_legs: int, mult: float = 1.0, fill: float | None = None
) -> float:
    """Fees and slippage on one open or close of `quotes` (one contract each). `fill` is a fraction
    of each leg's spread in place of the suite's model (the quarter-spread stress)."""
    sym, n = SPEC["symbol"], len(quotes)
    fee = (
        fees.ic_open_fee(sym, 1, legs=n, sell_legs=sell_legs, ndigits=4)
        if opening
        else fees.ic_close_fee(sym, 1, legs=n, sell_legs=sell_legs, ndigits=4)
    )
    cfg = {} if fill is None else {"tastytrade_costs": {"slippage_frac_of_spread": fill}}
    return mult * (fee + fees.slippage_dollars(quotes, 1, cfg, symbol=sym))


def spread_week(legs: dict, spot: float, *, mult: float = 1.0, fill: float | None = None) -> dict:
    """The spread held to expiry and settled at intrinsic off the expiry chain's forward: net after
    the opening costs (no closing trade), dollars at risk, and whether it lost the whole width."""
    pay = put_value(legs["short"], spot) - put_value(legs["long"], spot)
    c = costs(legs["quotes"], opening=True, sell_legs=1, mult=mult, fill=fill)
    return {
        "net": 100.0 * (legs["credit"] - pay) - c,
        "cost": c,
        "risk": 100.0 * (SPEC["width"] - legs["credit"]),
        "credit": 100.0 * legs["credit"],
        "max_loss": spot <= legs["long"],
    }


def calendar_week(
    strike: float, front, back_in, back_out, spot: float, *, mult: float = 1.0, fill: float | None = None
) -> dict:
    """The put calendar at `strike`: the week's put sold and the back monthly's bought at the entry
    close, the front settled at intrinsic and the back sold at the expiry close's mid. Or {"skip":
    why}. Its dollars at risk are the debit."""
    if back_in is None or back_out is None:
        return {"skip": "no back chain"}
    fq, bq, bx = front.by["P"].get(strike), back_in.by["P"].get(strike), back_out.by["P"].get(strike)
    if not (common.two_sided(fq) and common.two_sided(bq)):
        return {"skip": "calendar leg one-sided"}
    if not common.two_sided(bx):
        return {"skip": "no exit quote"}
    debit = _mid(bq) - _mid(fq)
    if debit <= 0:
        return {"skip": "no debit"}
    c = costs([bq, fq], opening=True, sell_legs=1, mult=mult, fill=fill) + costs(
        [bx], opening=False, sell_legs=1, mult=mult, fill=fill
    )
    return {
        "net": 100.0 * (_mid(bx) - put_value(strike, spot) - debit) - c,
        "cost": c,
        "risk": 100.0 * debit,
        "debit": 100.0 * debit,
    }


# --------------------------------------------------------------------------- pure: the weeks and the rule


def row(week: dict, got: dict, rate, prev_end: str | None) -> dict:
    """One week in the kit's fields."""
    days = 7 if prev_end is None else (date.fromisoformat(week["expiry"]) - date.fromisoformat(prev_end)).days
    return {
        "date": week["expiry"],
        "net": round(got["net"], 4),
        "cost": round(got["cost"], 4),
        "bp": got["risk"],
        "days": days,
        "rate": rate(week["entry"]),
        "financed": 0.0,
        "credit": round(got.get("credit", 0.0), 4),
        "how": "week",
    }


def es(nets: list[float], share: float) -> float:
    """Expected shortfall: the mean loss of the worst `share` of weeks, positive for a loss."""
    k = max(1, math.ceil(share * len(nets)))
    return -statistics.fmean(sorted(nets)[:k])


def tail_per_risk(weeks: list[dict], share: float) -> float | None:
    risk = statistics.fmean(w["bp"] for w in weeks) if weeks else 0.0
    return es([w["net"] for w in weeks], share) / risk if risk > 0 else None


def compare(hedged_w: list[dict], base: list[dict], rule: dict, *, resamples: int | None = None) -> dict:
    """The hedged book's tail per dollar at risk over the spread alone's on the same weeks, with a
    stationary block bootstrap of its log, both books drawn on the same weeks."""
    share = rule["tail_share"]
    by = {w["date"]: w for w in base}
    pairs = [(a, by[a["date"]]) for a in hedged_w if a["date"] in by]
    a_w, b_w = [p[0] for p in pairs], [p[1] for p in pairs]
    ta, tb = tail_per_risk(a_w, share), tail_per_risk(b_w, share)
    if not ta or not tb or ta <= 0 or tb <= 0:
        return {"weeks": len(pairs), "tail_ratio": None, "t": None}
    rng = random.Random(rule["seed"])
    logs = []
    for _ in range(resamples or rule["resamples"]):
        idx = stationary_indices(len(pairs), rule["block_weeks"], rng)
        sa = tail_per_risk([a_w[i] for i in idx], share)
        sb = tail_per_risk([b_w[i] for i in idx], share)
        if sa and sb and sa > 0 and sb > 0:
            logs.append(math.log(sa / sb))
    se = statistics.stdev(logs) if len(logs) > 1 else None
    ratio = ta / tb
    return {
        "weeks": len(pairs),
        "tail_ratio": ratio,
        "tail_hedged": ta,
        "tail_alone": tb,
        "se_log": se,
        "t": (-math.log(ratio) / se) if se else None,
    }


def capital(weeks: list[dict], rule: dict) -> dict:
    """The kit's capital check on weekly rows: net less the bill on the dollars at risk."""
    return checks.capital_check(
        [w["net"] for w in weeks],
        [w["bp"] for w in weeks],
        [w["days"] for w in weeks],
        [w["rate"] for w in weeks],
        t_bar=rule["capital_t_bar"],
        min_n=rule["min_n"],
    )


def _p(t: float | None) -> float:
    return 1.0 if t is None else 1.0 - statistics.NormalDist().cdf(t)


def _r(x: float | None, nd: int = 2):
    return None if x is None else round(x, nd)


def judge(
    arms: dict[str, list[dict]], counts: dict, rule: dict = FORECAST_RULE, *, resamples: int | None = None
) -> dict:
    """The rule over each arm's hedged book, in the queue's shape (`studyresult`): each word and
    one-line why, the tail comparison, Holm and the capital check beside. `counts[arm]` holds
    `weeks`, `unpriced`, `unhedged` and `max_losses`."""
    out, tails = {}, {}
    for a in ARMS:
        tails[a] = compare(arms.get(hedged(a), []), arms.get(a, []), rule, resamples=resamples)
    held = stats.holm({a: _p(tails[a]["t"]) for a in ARMS}, rule["holm"]["alpha"])
    for a in ARMS:
        h = arms.get(hedged(a), [])
        tail, cap, c = tails[a], capital(h, rule), counts.get(a, {})
        n, weeks = len(h), c.get("weeks", 0)
        unpriced = c.get("unpriced", 0) / weeks if weeks else 1.0
        unhedged = c.get("unhedged", 0) / n if n else 1.0
        losses = c.get("max_losses", 0)
        if n < rule["min_n"]:
            word, why = NO_VERDICT, f"{n} weeks, under {rule['min_n']}"
        elif unpriced > rule["max_unpriced_share"]:
            word, why = NO_VERDICT, f"{unpriced:.0%} of weeks unpriced, over {rule['max_unpriced_share']:.0%}"
        elif unhedged > rule["max_unhedged_share"]:
            word, why = NO_VERDICT, f"{unhedged:.0%} of weeks unhedged, over {rule['max_unhedged_share']:.0%}"
        elif losses < rule["min_max_losses"]:
            word, why = (
                NO_VERDICT,
                (f"{losses} weeks the spread lost its width, under {rule['min_max_losses']}"),
            )
        elif tail["tail_ratio"] is None:
            word, why = NO_VERDICT, "no losing tail in one of the books"
        else:
            tail_ok = (
                tail["tail_ratio"] <= rule["max_ratio"] and (tail["t"] or 0.0) >= rule["t_bar"] and held[a]
            )
            cap_ok = cap["verdict"] == PASS
            word = PASS if tail_ok and cap_ok else FAIL
            why = (
                f"tail ratio {tail['tail_ratio']:.3f} at t {_r(tail['t'])}, "
                f"Holm {'held' if held[a] else 'not held'} "
                f"({'clears' if tail_ok else 'misses'} the bar); capital {cap['verdict']} at t {_r(cap['t'])}"
            )
        out[hedged(a)] = {"n": n, "verdict": word, "why": why, "tail": tail, "holm": held[a], "capital": cap}
    return {
        "rule": studyresult.as_written(rule),
        "arms": out,
        "verdict": {k: v["verdict"] for k, v in out.items()},
    }


# --------------------------------------------------------------------------- plan and study


def requests() -> list[dict]:
    """Two paths a week: that week's expiry and the back monthly, each from the entry through the
    week's expiry. Writes `schedule.json` beside."""
    last = cal.previous_trading_day(date.today())
    weeks = schedule(date.fromisoformat(SPEC["first_session"]), last)
    write_text_atomic(
        common.out_dir(164) / "schedule.json",
        json.dumps({"through": last.isoformat(), "weeks": weeks}, indent=1),
    )
    out = []
    for w in weeks:
        for x in (w["expiry"], w["back"]):
            out.append(
                {"symbol": SPEC["symbol"], "expiration": x, "start": w["entry"], "through": w["expiry"]}
            )
    return out


def run_weeks(weeks: list[dict], inputs, conn, rep, *, phase: str = "weeks", mult: float = 1.0,
              fill: float | None = None) -> dict:  # fmt: skip
    """Every week's spread per arm, alone and with its calendar: `{"books": {book: [rows]},
    "counts": {arm: {...}}, "skipped": {arm: {why: n}}, "debits": [..]}`. Opens `phase` and reports
    each week read."""
    sym = SPEC["symbol"]
    rate = common.rate_reader(RATE_STALE_DAYS)
    books = {k: [] for a in ARMS for k in (a, hedged(a))}
    counts = {a: {"weeks": len(weeks), "unpriced": 0, "unhedged": 0, "max_losses": 0} for a in ARMS}
    skipped: dict[str, dict[str, int]] = {a: {} for a in ARMS}
    debits: list[float] = []
    prev: dict[str, str | None] = {a: None for a in ARMS}
    rep.split(phase, [sym] * len(weeks), unit="weeks")
    for w in weeks:
        rep.advance(phase, key=sym, current=w["entry"])

        def at(s: str, x: str):
            try:
                rep.at(phase, f"{x} on {s}")  # one report per chain read, each a seek by key
                return inputs.chain(conn, sym, s, x)
            except Undeclared:
                return None

        front, expiring = at(w["entry"], w["expiry"]), at(w["expiry"], w["expiry"])
        back_in, back_out = at(w["entry"], w["back"]), at(w["expiry"], w["back"])
        spot = expiring.forward if expiring is not None else None
        for a in ARMS:
            legs = spread_of(front, a)
            if "skip" not in legs and spot is None:
                legs = {"skip": "no expiry price"}
            if "skip" in legs:
                counts[a]["unpriced"] += 1
                skipped[a][legs["skip"]] = skipped[a].get(legs["skip"], 0) + 1
                continue
            sp = spread_week(legs, spot, mult=mult, fill=fill)
            counts[a]["max_losses"] += int(sp["max_loss"])
            cal_ = calendar_week(legs["short"], front, back_in, back_out, spot, mult=mult, fill=fill)
            if "skip" in cal_:
                counts[a]["unhedged"] += 1
                skipped[a][cal_["skip"]] = skipped[a].get(cal_["skip"], 0) + 1
                both = sp
            else:
                both = {k: sp[k] + cal_[k] for k in ("net", "cost", "risk")} | {"credit": sp["credit"]}
                if a == ARMS[0]:
                    debits.append(cal_["debit"])
            books[a].append(row(w, sp, rate, prev[a]))
            books[hedged(a)].append(row(w, both, rate, prev[a]))
            prev[a] = w["expiry"]
    return {"books": books, "counts": counts, "skipped": skipped, "debits": debits}


def trades(inputs, conn, rep: core_progress.Reporter) -> common.Fills:
    """Every week's books per arm, with the cost stresses beside. Reports each week read, overall
    and by symbol, in each phase."""
    weeks = json.loads((inputs.file.parent / "schedule.json").read_text(encoding="utf-8"))["weeks"]
    if getattr(inputs, "smoke", False):
        weeks = [w for w in weeks if w["expiry"] <= SPEC["smoke_through"]]
    got = run_weeks(weeks, inputs, conn, rep)
    beside = {}
    stresses = [(f"costs x{m}", {"mult": m}) for m in SPEC["cost_reported"]]
    stresses.append(("quarter fill", {"fill": SPEC["stress_fill_frac"]}))
    for name, kw in stresses:
        s = run_weeks(weeks, inputs, conn, rep, phase=name, **kw)
        for a in ARMS:
            beside[f"{hedged(a)}@{name}"] = s["books"][hedged(a)]
            beside[f"{a}@{name}"] = s["books"][a]
    extra = {"counts": got["counts"], "skipped": got["skipped"], "debits": got["debits"], "beside": beside}
    return common.Fills(model=got["books"], extra=extra)


def worst(weeks: list[dict], k: int = 10) -> list[dict]:
    return [{"date": w["date"], "net": w["net"]} for w in sorted(weeks, key=lambda w: w["net"])[:k]]


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The verdict block (the rule over each hedged book) and what is reported beside it: each book
    and stress on the capital check, the stresses' tail ratios, each year's nets, the worst ten weeks
    of each book, the calendar's debit (its median and the share of weeks over $300), and the weeks
    unpriced or unhedged and why."""
    extra = extra or {}
    doc = {"licence": common.LICENSE, "item": 164, **judge(arms, extra.get("counts", {}))}
    beside = extra.get("beside") or {}
    years: dict[str, dict[str, float]] = {}
    for a, weeks in {**arms, **beside}.items():
        for w in weeks:
            y = years.setdefault(w["date"][:4], {})
            y[a] = round(y.get(a, 0.0) + w["net"], 2)
    debits = extra.get("debits") or []
    doc["reported"] = {
        "capital": {a: capital(w, FORECAST_RULE) for a, w in {**arms, **beside}.items() if w},
        "stress_tail": {
            k: compare(w, beside.get(k.replace("+cal", ""), []), FORECAST_RULE, resamples=1000)
            for k, w in beside.items()
            if "+cal@" in k and w
        },
        "years": years,
        "worst_weeks": {a: worst(w) for a, w in arms.items()},
        "calendar_debit": {
            "median": statistics.median(debits) if debits else None,
            "share_over_300": (sum(1 for d in debits if d > 300) / len(debits)) if debits else None,
        },
        "counts": extra.get("counts"),
        "skipped": extra.get("skipped"),
    }
    return doc


def rows_file(got, doc: dict) -> list[dict]:
    """The rows beside the result: every book's weeks over the one judged window."""
    arms = got.model if isinstance(got, common.Fills) else got
    days = sorted(r["date"] for rows in arms.values() for r in rows)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    head = {
        "study": "item164",
        "inputs": doc.get("inputs"),
        "fills": ["model"],
        "verdict_fill": "model",
        "windows": kit_rows.judged_parts(span, []),
    }
    out = [head]
    for arm, rows in arms.items():
        for r in rows:
            out.append(
                {"window": "judged", "fill": "model", "arm": arm, **{k: r.get(k) for k in kit_rows.FIELDS}}
            )
    return out


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`)."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(
        args, 164, chainsource.source(requests), trades=trades, result_doc=result_doc, rows_file=rows_file
    )


if __name__ == "__main__":
    sys.exit(main())
