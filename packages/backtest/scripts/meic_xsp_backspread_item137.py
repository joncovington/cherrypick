"""Item 137: MEIC's live rule with a monthly XSP 1x2 put backspread: does it cut the tail more than it costs?

The declaration is research/edge-hypotheses-plan.md section 137; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

Two books on the same weeks: MEIC alone (item 73's `n1`, live's `pm-200`, replayed by the backtest's
own MEIC engine over the full set's SPX store) and the same plus one XSP 1x2 put backspread opened on
the first full session of each month (sell the put nearest -0.25 delta, buy two nearest -0.10, on the
standard monthly 45 to 60 days out), marked at each close's mid and closed at the first close 21 days
or fewer before its expiry. Judged by item 109's statistic on the pair, not the kit's three bars:

- **tail:** `tail_ratio`, the hedged book's expected shortfall at 5% of weekly net over its mean
  dollars at risk, over the same for MEIC alone, at most 0.80, with log `tail_ratio` under zero at
  t >= 2 by a stationary block bootstrap over weeks (both books drawn on the same weeks);
- **cost:** the hedged book's weekly net less the bill on its dollars at risk passes the kit's
  capital check at t >= 2.

- `plan`: the XSP paths each month's hedge reads (`{results}/path_requests.json`), the schedule
  beside it (`schedule.json`) and the MEIC arm registry frozen (`meic.risk.json`).
- `study`: the MEIC run (`--smoke`: its first three months only, inside the runner's design
  window), each hedge unit over its path, the weekly rows and the verdict (`{results}/results.json`).
"""

from __future__ import annotations

import copy
import json
import math
import os
import random
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import calendar as cal
from cherrypick.core import fees, home, studyresult
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic
from cherrypick.core.stats import stationary_indices

from cherrypick.backtest.study import calendars as kc
from cherrypick.backtest.study import chainsource, checks, cli, common
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study.chains import _mid
from cherrypick.backtest.study.inputs import Undeclared

sys.path.insert(0, str(Path(__file__).parent))

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. Not the kit's three bars (this
#: judges a hedge on a book, as item 109 judged caps), so the script writes the arm's word itself.
RULE = {
    "kind": "hedge_tail",
    "statistic": "tail_ratio",
    "tail_share": 0.05,
    "max_ratio": 0.80,
    "t_bar": 2.0,
    "capital_t_bar": 2.0,
    "min_n": 100,
    "min_payouts": 3,
    "max_unhedged_share": 0.10,
    "block_weeks": 4,
    "resamples": 10_000,
    "seed": 137,
    "splits": [],
}

#: The trade, as the plan's section 137 states it in words.
SPEC = {
    "meic_arm": "n1",  # item 73's n1: pm-200, one condor 14:00-14:30, its 2x stop resting
    "store_tag": "full",
    "first_session": "2020-01-03",
    "smoke_through": "2020-03-31",
    "symbol": "XSP",
    "entry_days": (40, 60),
    "entry_target": 52,
    "short_delta": 0.25,
    "long_delta": 0.10,
    "long_ratio": 2,
    "exit_days": 21,
    "stress_fill_frac": 0.25,
    "cost_reported": (1.5, 2.0),
    "min_two_sided": 0.60,
    "min_strikes": 15,
}

JUDGED_ARM = "hedged"
PASS, FAIL, NO_VERDICT = studyresult.WORDS
RATE_STALE_DAYS = 10

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
#: A sample of the paths is fetched first and the study runs on it (`smoke`), so a crash or an arm that
#: judges no trades shows in minutes, not after the whole fetch (#1072); the queue's study-first
#: rule runs the smoke as soon as the sample is in.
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


# --------------------------------------------------------------------------- pure: the schedule


def first_full_session(year: int, month: int) -> date:
    """The month's first trading session that is not an early close."""
    d = date(year, month, 1)
    while not cal.is_trading_day(d) or cal.is_early_close(d):
        d += timedelta(days=1)
    return d


def hedge_expiry(entry: date) -> date | None:
    """The standard monthly 40 to 60 days after `entry`, the nearest 52 (the earlier on a tie)."""
    lo, hi = SPEC["entry_days"]
    ok = [m for m in kc.monthlies_between(entry, entry + timedelta(days=hi)) if lo <= (m - entry).days <= hi]
    return min(ok, key=lambda m: (abs((m - entry).days - SPEC["entry_target"]), m)) if ok else None


def exit_session(entry: date, expiry: date) -> date:
    """The first trading session after `entry` that is 21 days or fewer before `expiry`."""
    d = entry + timedelta(days=1)
    while not cal.is_trading_day(d) or (expiry - d).days > SPEC["exit_days"]:
        d += timedelta(days=1)
    return d


def schedule(first: date, last: date) -> list[dict]:
    """Every month's hedge unit from `first`'s month with an entry on or before `last`: its entry,
    expiry and exit session, the exit capped at `last` and the unit marked `open_at_end` when it
    would fall after. The first month enters on its first full session even if that is before
    `first` (MEIC's first stored session), since the XSP chains reach it."""
    out, y, m = [], first.year, first.month
    while (y, m) <= (last.year, last.month):
        e = first_full_session(y, m)
        x = hedge_expiry(e)
        if e <= last and x is not None:
            xd = exit_session(e, x)
            out.append(
                {
                    "entry": e.isoformat(),
                    "expiry": x.isoformat(),
                    "exit": min(xd, last).isoformat(),
                    "open_at_end": xd > last,
                }
            )
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def trading_days(first: str, last: str) -> list[str]:
    """The exchange's trading days from `first` to `last`, both included: a path's sessions, each
    read by key (a session the store holds no chain for reads as None and keeps the last mids)."""
    out, d, end = [], date.fromisoformat(first), date.fromisoformat(last)
    while d <= end:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


# --------------------------------------------------------------------------- pure: the hedge


def meets_floor(chain) -> bool:
    """`storequality`'s floor on one chain: 60% of its quotes two-sided and 15 strikes a side."""
    qs = [q for side in chain.by.values() for q in side.values()]
    if not qs:
        return False
    two = sum(1 for q in qs if common.two_sided(q)) / len(qs)
    return two >= SPEC["min_two_sided"] and min(len(chain.by["C"]), len(chain.by["P"])) >= SPEC["min_strikes"]


def legs_of(chain) -> dict:
    """The 1x2 on an entry chain, or {"skip": why}: the put nearest -0.25 delta sold once and the
    put nearest -0.10 beyond it bought twice, each two-sided."""
    if chain is None:
        return {"skip": "no chain"}
    if not meets_floor(chain):
        return {"skip": "below the coverage floor"}
    if chain.forward is None:
        return {"skip": "no forward"}
    short = chain.nearest("P", SPEC["short_delta"])
    if short is None:
        return {"skip": "no short strike"}
    long_ = chain.nearest("P", SPEC["long_delta"], beyond=short["strike"])
    if long_ is None:
        return {"skip": "no long strike"}
    if not (common.two_sided(short) and common.two_sided(long_)):
        return {"skip": "one-sided"}
    return {"short": short["strike"], "long": long_["strike"]}


def unit_value(short_mid: float, long_mid: float) -> float:
    """The unit's value at mids, in dollars: long twice the far put, short once the near."""
    return 100.0 * (SPEC["long_ratio"] * long_mid - short_mid)


def loss_zone(short_k: float, long_k: float, entry_value: float) -> float:
    """What the unit loses held to expiry with the index at the long strike: the strikes' gap on the
    one short, plus what was paid for it (a credit received lowers it)."""
    return 100.0 * (short_k - long_k) + entry_value


def leg_costs(quotes: list[dict], *, opening: bool, mult: float = 1.0, fill: float | None = None) -> float:
    """Fees and slippage on the three contracts (one short, two long) of one open or close. `fill`
    is a fraction of each leg's spread in place of the suite's model (the quarter-spread stress)."""
    sym = SPEC["symbol"]
    legs = [quotes[0]] + [quotes[1]] * SPEC["long_ratio"]
    n = len(legs)
    fee = (
        fees.ic_open_fee(sym, 1, legs=n, sell_legs=1, ndigits=4)
        if opening
        else fees.ic_close_fee(sym, 1, legs=n, sell_legs=SPEC["long_ratio"], ndigits=4)
    )
    cfg = {} if fill is None else {"tastytrade_costs": {"slippage_frac_of_spread": fill}}
    return mult * (fee + fees.slippage_dollars(legs, 1, cfg, symbol=sym))


def run_unit(unit: dict, chain_at, *, mult: float = 1.0, fill: float | None = None) -> dict:
    """One hedge unit over its stored sessions (`unit["sessions"]`, entry to exit), or {"skip": why}.
    `chain_at(session)` is the stored chain or None. Returns each session's change in value
    (`marks`) and costs (`costs`), the loss zone (`risk`), the sessions held, the legs and whether
    the long strike finished in the money (the exit chain's forward below it). A leg unquoted on a
    later session keeps its last mid; the exit closes at mid less costs, unless the unit is still
    open at the run's end, where it is marked and left."""
    entry = chain_at(unit["entry"])
    legs = legs_of(entry)
    if "skip" in legs:
        return legs
    sq, lq = entry.by["P"][legs["short"]], entry.by["P"][legs["long"]]
    last = {"short": _mid(sq), "long": _mid(lq)}
    v0 = unit_value(last["short"], last["long"])
    marks = {unit["entry"]: 0.0}
    costs = {unit["entry"]: leg_costs([sq, lq], opening=True, mult=mult, fill=fill)}
    prev, exit_q, fwd = v0, [sq, lq], entry.forward
    held = [unit["entry"]]
    for s in unit["sessions"]:
        if s <= unit["entry"]:
            continue
        held.append(s)
        ch = chain_at(s)
        if ch is not None:
            for k, key in ((legs["short"], "short"), (legs["long"], "long")):
                q = ch.by["P"].get(k)
                if common.two_sided(q):
                    last[key] = _mid(q)
            exit_q = [ch.by["P"].get(legs["short"]) or exit_q[0], ch.by["P"].get(legs["long"]) or exit_q[1]]
            fwd = ch.forward or fwd
        v = unit_value(last["short"], last["long"])
        marks[s] = v - prev
        prev = v
    if not unit.get("open_at_end"):
        costs[held[-1]] = costs.get(held[-1], 0.0) + leg_costs(exit_q, opening=False, mult=mult, fill=fill)
    return {
        "marks": marks,
        "costs": costs,
        "risk": loss_zone(legs["short"], legs["long"], v0),
        "sessions": held,
        "legs": legs,
        "entry_value": v0,
        "paid_out": fwd is not None and fwd < legs["long"],
    }


# --------------------------------------------------------------------------- pure: the books and weeks


def books(meic: dict[str, dict], hedge: dict[str, dict]) -> dict[str, dict[str, dict]]:
    """Each book's sessions over every session either holds: MEIC alone, and MEIC plus the hedge.
    A session is `{net, cost, risk, credit}`, `net` after costs."""
    zero = {"net": 0.0, "cost": 0.0, "risk": 0.0, "credit": 0.0}
    days = set(meic) | set(hedge)
    base = {s: {**zero, **meic.get(s, {})} for s in days}
    both = {
        s: {k: base[s][k] + hedge.get(s, {}).get(k, 0.0) for k in ("net", "cost", "risk")}
        | {"credit": base[s]["credit"]}
        for s in days
    }
    return {"meic": base, JUDGED_ARM: both}


def weekly(days: dict[str, dict], rate) -> list[dict]:
    """Each week's row in the kit's fields: `date` its last session, `net` and `cost` summed, `bp`
    the mean of its sessions' dollars at risk, `days` the calendar days since the last week's end
    (7 for the first), `rate` the bill before its first session, `credit` summed."""
    by: dict[tuple[int, int], list[str]] = {}
    for s in sorted(days):
        by.setdefault(date.fromisoformat(s).isocalendar()[:2], []).append(s)
    out, prev_end = [], None
    for wk in sorted(by):
        ss = by[wk]
        end = date.fromisoformat(ss[-1])
        out.append(
            {
                "date": ss[-1],
                "net": round(sum(days[s]["net"] for s in ss), 4),
                "cost": round(sum(days[s]["cost"] for s in ss), 4),
                "bp": statistics.fmean(days[s]["risk"] for s in ss),
                "days": 7 if prev_end is None else (end - prev_end).days,
                "rate": rate(ss[0]),
                "financed": 0.0,
                "credit": round(sum(days[s].get("credit", 0.0) for s in ss), 4),
                "how": "week",
            }
        )
        prev_end = end
    return out


def es(nets: list[float], share: float) -> float:
    """Expected shortfall: the mean loss of the worst `share` of weeks, positive for a loss."""
    k = max(1, math.ceil(share * len(nets)))
    return -statistics.fmean(sorted(nets)[:k])


def tail_per_risk(weeks: list[dict], share: float) -> float | None:
    risk = statistics.fmean(w["bp"] for w in weeks) if weeks else 0.0
    return es([w["net"] for w in weeks], share) / risk if risk > 0 else None


def compare(hedged: list[dict], base: list[dict], rule: dict, *, resamples: int | None = None) -> dict:
    """Item 109's statistic: the hedged book's tail per dollar at risk over MEIC's on the same weeks,
    with a stationary block bootstrap of its log, both books drawn on the same weeks."""
    share = rule["tail_share"]
    by = {w["date"]: w for w in base}
    pairs = [(a, by[a["date"]]) for a in hedged if a["date"] in by]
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
        "tail_meic": tb,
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


def _r(x: float | None, nd: int = 2):
    return None if x is None else round(x, nd)


def judge(
    arms: dict[str, list[dict]], counts: dict, rule: dict = RULE, *, resamples: int | None = None
) -> dict:
    """RULE over the hedged book, in the queue's shape (`studyresult`): the arm's word and one-line
    why, with the tail comparison and the capital check beside. `counts` holds `months`,
    `unhedged` and `payouts`."""
    hedged, base = arms.get(JUDGED_ARM, []), arms.get("meic", [])
    tail = compare(hedged, base, rule, resamples=resamples)
    cap = capital(hedged, rule)
    n, months = len(hedged), counts.get("months", 0)
    unhedged = counts.get("unhedged", 0) / months if months else 1.0
    payouts = counts.get("payouts", 0)
    if n < rule["min_n"]:
        word, why = NO_VERDICT, f"{n} weeks, under {rule['min_n']}"
    elif payouts < rule["min_payouts"]:
        word, why = (
            NO_VERDICT,
            f"{payouts} months with the long puts in the money, under {rule['min_payouts']}",
        )
    elif unhedged > rule["max_unhedged_share"]:
        word, why = NO_VERDICT, f"{unhedged:.0%} of months unhedged, over {rule['max_unhedged_share']:.0%}"
    elif tail["tail_ratio"] is None:
        word, why = NO_VERDICT, "no losing tail in one of the books"
    else:
        tail_ok = tail["tail_ratio"] <= rule["max_ratio"] and (tail["t"] or 0.0) >= rule["t_bar"]
        cap_ok = cap["verdict"] == PASS
        word = PASS if tail_ok and cap_ok else FAIL
        why = (
            f"tail ratio {tail['tail_ratio']:.3f} at t {_r(tail['t'])} "
            f"({'clears' if tail_ok else 'misses'} the bar); capital {cap['verdict']} at t {_r(cap['t'])}"
        )
    return {
        "rule": studyresult.as_written(rule),
        "arms": {JUDGED_ARM: {"n": n, "verdict": word, "why": why, "tail": tail, "capital": cap}},
        "verdict": {JUDGED_ARM: word},
    }


# --------------------------------------------------------------------------- the MEIC replay


def freeze_registry() -> Path:
    """Item 73's registry (its `n1` built on the machine's `pm-200`, checked as item 73 checks it),
    frozen beside the plan once, so a later edit to the machine's config cannot move the replay."""
    from meic_1400_stack_item73 import study_registry

    path = common.out_dir(137) / "meic.risk.json"
    if not path.is_file():
        registry = json.loads((home.config_dir() / "meic.risk.json").read_text(encoding="utf-8"))
        write_text_atomic(path, json.dumps(study_registry(registry), indent=1))
    return path


def run_settings() -> dict:
    """The backtest settings for the MEIC run: the full set's store, its history from 2020."""
    from cherrypick.backtest import settings as bsettings

    s = copy.deepcopy(bsettings.load(None))
    s["store"]["tag"] = SPEC["store_tag"]
    s["windows"]["design"][0] = SPEC["first_session"]
    return s


def meic_sessions(smoke: bool, rep: core_progress.Reporter) -> dict:
    """`{"sessions": {session: {net, cost, credit, risk}}, "run_id", "vix_fallback_sessions"}` for
    MEIC's arm from one runner run over the window (its first three months on a smoke). The full
    run reads every stored session, the runner's holdout dates included."""
    from meic_1400_stack_item73 import by_arm_day, session_bp
    from meic_xsp_item72 import ledger_rows, session_rows

    from cherrypick.backtest import paths, runner

    os.environ["MEIC_RISK_CONFIG"] = str(freeze_registry())
    rep.split("meic", ["SPX"], unit="runs")
    report = runner.run(
        run_settings(),
        [SPEC["meic_arm"]],
        runner.ALL,
        module="meic",
        cadence=60,
        start=SPEC["first_session"],
        end=SPEC["smoke_through"] if smoke else None,
        spend_holdout=not smoke,
        log=lambda line: rep.note(str(line)[:200]),
    )
    rep.advance("meic", key="SPX", current="replayed")
    run_id = report["run_id"]
    arm = SPEC["meic_arm"]
    sess = session_rows(run_id).get(arm, {})
    ledger = by_arm_day(
        [r for r in ledger_rows(paths.results_dir() / "runs" / run_id) if r.get("arm") == arm]
    )
    out = {}
    for day, row in sess.items():
        held = ledger.get(arm, {}).get(day, [])
        out[day] = {
            "net": float(row["net"] or 0.0),
            "cost": float(row["fees"] or 0.0),
            "credit": sum(
                100.0 * float(t.get("net_credit") or 0) * int(t.get("quantity") or 1) for t in held
            ),
            "risk": session_bp(held) if held else 0.0,
        }
    return {"sessions": out, "run_id": run_id, "vix_fallback_sessions": report.get("vix_fallback_sessions")}


# --------------------------------------------------------------------------- plan and study


def requests() -> list[dict]:
    """One path per month's hedge unit: its expiry from the entry session through its exit. Writes
    `schedule.json` beside and freezes the MEIC registry."""
    last = cal.previous_trading_day(date.today())
    units = schedule(date.fromisoformat(SPEC["first_session"]), last)
    freeze_registry()
    write_text_atomic(
        common.out_dir(137) / "schedule.json",
        json.dumps({"through": last.isoformat(), "units": units}, indent=1),
    )
    return [
        {"symbol": SPEC["symbol"], "expiration": u["expiry"], "start": u["entry"], "through": u["exit"]}
        for u in units
    ]


def hedge_days(
    units: list[dict],
    inputs,
    conn,
    rep,
    *,
    phase: str = "hedge",
    mult: float = 1.0,
    fill: float | None = None,
) -> dict:
    """Each unit run over its stored path: `{"days": {session: {net, cost, risk}}, "units": [...],
    "skipped": {why: count}}`, `net` after costs. Opens `phase` and reports each unit read."""
    days: dict[str, dict] = {}
    done, skipped = [], {}
    rep.split(phase, [SPEC["symbol"]] * len(units), unit="months")
    for u in units:
        rep.advance(phase, key=SPEC["symbol"], current=u["entry"])
        path = {**u, "sessions": trading_days(u["entry"], u["exit"])}

        def chain_at(s: str, x: str = u["expiry"]):
            rep.at(phase, f"{x} on {s}")  # one report per session read, each a seek by key
            return inputs.chain(conn, SPEC["symbol"], s, x)

        try:
            got = run_unit(path, chain_at, mult=mult, fill=fill)
        except Undeclared:
            got = {"skip": "not requested"}
        if "skip" in got:
            skipped[got["skip"]] = skipped.get(got["skip"], 0) + 1
            continue
        for s in got["sessions"]:
            d = days.setdefault(s, {"net": 0.0, "cost": 0.0, "risk": 0.0})
            c = got["costs"].get(s, 0.0)
            d["net"] += got["marks"].get(s, 0.0) - c
            d["cost"] += c
            d["risk"] += got["risk"]
        done.append(
            {"entry": u["entry"], "legs": got["legs"], "risk": got["risk"], "paid_out": got["paid_out"]}
        )
    return {"days": days, "units": done, "skipped": skipped}


def trades(inputs, conn, rep: core_progress.Reporter) -> common.Fills:
    """The MEIC run, each hedge unit over its path, and both books' weekly rows, with the stresses
    and the hedge alone beside. Reports the MEIC run and each unit read, overall and by symbol."""
    smoke = bool(getattr(inputs, "smoke", False))
    units = json.loads((inputs.file.parent / "schedule.json").read_text(encoding="utf-8"))["units"]
    if smoke:
        units = [u for u in units if u["entry"] <= SPEC["smoke_through"]]
    meic = meic_sessions(smoke, rep)
    rate = common.rate_reader(RATE_STALE_DAYS)
    hedge = hedge_days(units, inputs, conn, rep)
    arms = {k: weekly(v, rate) for k, v in books(meic["sessions"], hedge["days"]).items()}
    beside = {"hedge alone": weekly(hedge["days"], rate) if hedge["days"] else []}
    stresses = [(f"hedged@costs x{m}", {"mult": m}) for m in SPEC["cost_reported"]]
    stresses.append(("hedged@quarter fill", {"fill": SPEC["stress_fill_frac"]}))
    for name, kw in stresses:
        h = hedge_days(units, inputs, conn, rep, phase=name, **kw)
        beside[name] = weekly(books(meic["sessions"], h["days"])[JUDGED_ARM], rate)
    counts = {
        "months": len(units),
        "unhedged": sum(hedge["skipped"].values()),
        "payouts": sum(1 for u in hedge["units"] if u["paid_out"]),
    }
    extra = {
        "counts": counts,
        "skipped": hedge["skipped"],
        "units": hedge["units"],
        "beside": beside,
        "run_id": meic["run_id"],
        "vix_fallback_sessions": meic["vix_fallback_sessions"],
    }
    return common.Fills(model=arms, extra=extra)


def worst(weeks: list[dict], k: int = 10) -> list[dict]:
    return [{"date": w["date"], "net": w["net"]} for w in sorted(weeks, key=lambda w: w["net"])[:k]]


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The verdict block (RULE over the hedged book) and what is reported beside it: each book, the
    hedge alone and the stresses on the capital check, the stresses' tail ratios, each year's nets,
    the worst ten weeks of each book, the hedge's net cost as a share of MEIC's credit, and the
    months unhedged and why."""
    extra = extra or {}
    doc = {"licence": common.LICENSE, "item": 137, **judge(arms, extra.get("counts", {}))}
    beside = extra.get("beside") or {}
    years: dict[str, dict[str, float]] = {}
    for a, weeks in {**arms, **beside}.items():
        for w in weeks:
            y = years.setdefault(w["date"][:4], {})
            y[a] = round(y.get(a, 0.0) + w["net"], 2)
    credit = sum(w["credit"] for w in arms.get("meic", []))
    hedge_net = sum(w["net"] for w in beside.get("hedge alone", []))
    doc["reported"] = {
        "capital": {a: capital(w, RULE) for a, w in {**arms, **beside}.items() if w},
        "stress_tail": {
            k: compare(w, arms.get("meic", []), RULE, resamples=1000)
            for k, w in beside.items()
            if k.startswith("hedged@") and w
        },
        "years": years,
        "worst_weeks": {a: worst(w) for a, w in arms.items()},
        "hedge_cost_share_of_credit": (-hedge_net / credit) if credit else None,
        "counts": extra.get("counts"),
        "skipped": extra.get("skipped"),
        "units": extra.get("units"),
        "run_id": extra.get("run_id"),
        "vix_fallback_sessions": extra.get("vix_fallback_sessions"),
    }
    return doc


def rows_file(got, doc: dict) -> list[dict]:
    """The rows beside the result: both books' weeks over the one judged window."""
    arms = got.model if isinstance(got, common.Fills) else got
    days = sorted(r["date"] for rows in arms.values() for r in rows)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    head = {
        "study": "item137",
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
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`): the requests file, the
    progress file, the rows beside the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(
        args, 137, chainsource.source(requests), trades=trades, result_doc=result_doc, rows_file=rows_file
    )


if __name__ == "__main__":
    sys.exit(main())
