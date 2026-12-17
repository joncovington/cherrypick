"""Item 166: a weekly SPY double calendar at one expected move, entered only in VIX contango.

The declaration is research/items/item166.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

Each week, at the close of its first full session, sell that week's put and call at the strikes
nearest the forward less and plus the front's expected move (its at-the-money straddle's mid), and buy
the same strikes on the standard monthly 21 to 56 days out, nearest 35. At the week's expiry close the
front legs settle at intrinsic and the back legs are sold at mid.

- `contango` (judged, the kit's capital and tail bars): only weeks whose entry's prior session closed
  with VIX below VIX3M (Cboe's public daily files).
- `always` (reported beside, the control): every week.

- `plan`: two paths a week (the week's expiry and the back monthly, entry through the week's expiry),
  the schedule beside (`schedule.json`).
- `study`: every week's calendar, the verdict (`{results}/results.json`).
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta

from cherrypick.core import calendar as cal
from cherrypick.core import fees, volindex
from cherrypick.core import progress as core_progress
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import calendars as kc
from cherrypick.backtest.study import chainsource, cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.chains import _mid
from cherrypick.backtest.study.inputs import Undeclared

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's bars on the filtered arm, one row a week (bp = the debit). No delta bar: the two sides
#: sit one expected move either side of the forward, so the position starts near flat and a financed
#: share of SPY would be about nothing. One run from 2020, no split.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "holdout_min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 166, "max_ratio": 2.0},
    "delta": False,
    "splits": [],
    "coverage": {"max_skipped_share": 0.10},
}

SPEC = {
    "symbol": "SPY",
    "first_session": "2020-01-02",
    "smoke_through": "2020-03-31",
    "back_days": (21, 56),  # 35 days wide, so every week has one
    "back_target": 35,
    "min_two_sided": 0.60,
    "min_strikes": 15,
    "cost_reported": (1.5, 2.0),
}

JUDGED = "contango"
CONTROL = "always"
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
    and back monthly."""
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


# --------------------------------------------------------------------------- pure: the filter


def contango(entry: str, vix: dict[str, float], vix3m: dict[str, float]) -> bool | None:
    """Whether the session before `entry` closed with VIX below VIX3M; None when either close is
    missing that session."""
    prev = cal.previous_trading_day(date.fromisoformat(entry)).isoformat()
    a, b = vix.get(prev), vix3m.get(prev)
    if a is None or b is None:
        return None
    return a < b


# --------------------------------------------------------------------------- pure: the trade


def meets_floor(chain) -> bool:
    """`storequality`'s floor on one chain: 60% of its quotes two-sided and 15 strikes a side."""
    qs = [q for side in chain.by.values() for q in side.values()]
    if not qs:
        return False
    two = sum(1 for q in qs if common.two_sided(q)) / len(qs)
    return two >= SPEC["min_two_sided"] and min(len(chain.by["C"]), len(chain.by["P"])) >= SPEC["min_strikes"]


def expected_move(chain) -> float | None:
    """The front's at-the-money straddle at mid: the strike nearest the forward, both sides two-sided."""
    ks = [k for k in chain.by["C"] if k in chain.by["P"]]
    if not ks or chain.forward is None:
        return None
    k = min(ks, key=lambda s: (abs(s - chain.forward), s))
    c, p = chain.by["C"][k], chain.by["P"][k]
    if not (common.two_sided(c) and common.two_sided(p)):
        return None
    return _mid(c) + _mid(p)


def strikes_of(front) -> dict:
    """The put and call strikes, or {"skip": why}: the listed strikes nearest the forward less and
    plus the expected move (the lower on a tie)."""
    if front is None:
        return {"skip": "no chain"}
    if not meets_floor(front):
        return {"skip": "below the coverage floor"}
    if front.forward is None:
        return {"skip": "no forward"}
    em = expected_move(front)
    if em is None:
        return {"skip": "no straddle"}
    put_k = min(front.by["P"], key=lambda k: (abs(k - (front.forward - em)), k))
    call_k = min(front.by["C"], key=lambda k: (abs(k - (front.forward + em)), k))
    return {"put": put_k, "call": call_k, "em": em}


def intrinsic(right: str, strike: float, spot: float) -> float:
    return max(strike - spot, 0.0) if right == "P" else max(spot - strike, 0.0)


def costs(quotes: list[dict], *, opening: bool, sell_legs: int, mult: float = 1.0) -> float:
    """Fees and slippage on one open or close of `quotes`, one contract each."""
    sym, n = SPEC["symbol"], len(quotes)
    fee = (
        fees.ic_open_fee(sym, 1, legs=n, sell_legs=sell_legs, ndigits=4)
        if opening
        else fees.ic_close_fee(sym, 1, legs=n, sell_legs=sell_legs, ndigits=4)
    )
    return mult * (fee + fees.slippage_dollars(quotes, 1, {}, symbol=sym))


def week_trade(week: dict, front, back_in, back_out, spot: float | None, *, mult: float = 1.0) -> dict:
    """The double calendar over one week, or {"skip": why}: `net` after costs, `debit` and `cost` in
    dollars. The front legs settle at intrinsic off `spot` (the expiry close's forward); the back legs
    are sold at the expiry close's mid."""
    ks = strikes_of(front)
    if "skip" in ks:
        return ks
    if back_in is None or back_out is None:
        return {"skip": "no back chain"}
    if spot is None:
        return {"skip": "no expiry price"}
    legs = (("P", ks["put"]), ("C", ks["call"]))
    fq = [front.by[r].get(k) for r, k in legs]
    bq = [back_in.by[r].get(k) for r, k in legs]
    bx = [back_out.by[r].get(k) for r, k in legs]
    if not all(common.two_sided(q) for q in fq + bq):
        return {"skip": "a leg one-sided"}
    if not all(common.two_sided(q) for q in bx):
        return {"skip": "no exit quote"}
    debit = sum(_mid(q) for q in bq) - sum(_mid(q) for q in fq)
    if debit <= 0:
        return {"skip": "no debit"}
    settle = sum(intrinsic(r, k, spot) for r, k in legs)
    c = costs(bq + fq, opening=True, sell_legs=2, mult=mult) + costs(
        bx, opening=False, sell_legs=2, mult=mult
    )
    return {
        "net": 100.0 * (sum(_mid(q) for q in bx) - settle - debit) - c,
        "debit": 100.0 * debit,
        "cost": c,
        "strikes": ks,
    }


def row(week: dict, got: dict, rate) -> dict:
    """One week in the kit's fields, dated at its entry."""
    return {
        "date": week["entry"],
        "net": round(got["net"], 4),
        "cost": round(got["cost"], 4),
        "bp": got["debit"],
        "days": (date.fromisoformat(week["expiry"]) - date.fromisoformat(week["entry"])).days,
        "rate": rate(week["entry"]),
        "financed": 0.0,
    }


# --------------------------------------------------------------------------- plan and study


def requests() -> list[dict]:
    """Two paths a week: that week's expiry and the back monthly, each from the entry through the
    week's expiry. Writes `schedule.json` beside."""
    last = cal.previous_trading_day(date.today())
    weeks = schedule(date.fromisoformat(SPEC["first_session"]), last)
    write_text_atomic(
        common.out_dir(166) / "schedule.json",
        json.dumps({"through": last.isoformat(), "weeks": weeks}, indent=1),
    )
    out = []
    for w in weeks:
        for x in (w["expiry"], w["back"]):
            out.append(
                {"symbol": SPEC["symbol"], "expiration": x, "start": w["entry"], "through": w["expiry"]}
            )
    return out


def run_weeks(weeks, filt, inputs, conn, rep, *, phase: str = "weeks", mult: float = 1.0) -> dict:
    """Every week's trade: `{"rows": {arm: [...]}, "coverage": {arm: {eligible, skipped}},
    "skipped": {why: n}}`. `filt[entry]` is the week's contango reading. Opens `phase` and reports
    each chain read."""
    sym = SPEC["symbol"]
    rate = common.rate_reader(RATE_STALE_DAYS)
    rows = {JUDGED: [], CONTROL: []}
    cov = {a: {"eligible": [], "skipped": []} for a in rows}
    skipped: dict[str, int] = {}
    rep.split(phase, [sym] * len(weeks), unit="weeks")
    for w in weeks:
        rep.advance(phase, key=sym, current=w["entry"])

        def at(s: str, x: str):
            rep.at(phase, f"{x} on {s}")  # one report per chain read, each a seek by key
            try:
                return inputs.chain(conn, sym, s, x)
            except Undeclared:
                return None

        front, expiring = at(w["entry"], w["expiry"]), at(w["expiry"], w["expiry"])
        back_in, back_out = at(w["entry"], w["back"]), at(w["expiry"], w["back"])
        spot = expiring.forward if expiring is not None else None
        got = week_trade(w, front, back_in, back_out, spot, mult=mult)
        arms = [CONTROL] + ([JUDGED] if filt.get(w["entry"]) else [])
        for a in arms:
            cov[a]["eligible"].append(w["entry"])
            if "skip" in got:
                cov[a]["skipped"].append(w["entry"])
            else:
                rows[a].append(row(w, got, rate))
        if "skip" in got:
            skipped[got["skip"]] = skipped.get(got["skip"], 0) + 1
    return {"rows": rows, "coverage": cov, "skipped": skipped}


def trades(inputs, conn, rep: core_progress.Reporter) -> common.Fills:
    """Every week's double calendar, the judged arm and its control, with the cost stresses beside.
    Reports each week and chain read, overall and by symbol, in each phase."""
    weeks = json.loads((inputs.file.parent / "schedule.json").read_text(encoding="utf-8"))["weeks"]
    if getattr(inputs, "smoke", False):
        weeks = [w for w in weeks if w["expiry"] <= SPEC["smoke_through"]]
    vix, vix3m = volindex.closes("VIX"), volindex.closes("VIX3M")
    if not vix or not vix3m:
        raise SystemExit("no Cboe VIX or VIX3M history in the market files: item 166 filters on them")
    filt = {w["entry"]: contango(w["entry"], vix, vix3m) for w in weeks}
    got = run_weeks(weeks, filt, inputs, conn, rep)
    beside = {CONTROL: got["rows"][CONTROL]}
    for m in SPEC["cost_reported"]:
        s = run_weeks(weeks, filt, inputs, conn, rep, phase=f"costs x{m}", mult=m)
        beside[f"{JUDGED}@costs x{m}"] = s["rows"][JUDGED]
    readings = {
        "contango": sum(1 for v in filt.values() if v is True),
        "backwardation": sum(1 for v in filt.values() if v is False),
        "no reading": sum(1 for v in filt.values() if v is None),
    }
    extra = {
        "coverage": {JUDGED: got["coverage"][JUDGED]},
        "beside": beside,
        "skipped": got["skipped"],
        "readings": readings,
    }
    return common.Fills(model={JUDGED: got["rows"][JUDGED]}, extra=extra)


def report(rows: list[dict]) -> dict:
    """Beside the verdict for one arm: its weeks, net, mean debit and win share."""
    n = len(rows)
    return {
        "n": n,
        "net": round(sum(r["net"] for r in rows), 2),
        "mean_debit": round(sum(r["bp"] for r in rows) / n, 2) if n else None,
        "wins": round(sum(1 for r in rows if r["net"] > 0) / n, 4) if n else None,
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block judged by RULE with the arm's one-line `why`, the shape the queue
    records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it: the
    control and the cost stresses (never judged), the weeks skipped and why, and the filter's
    readings."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": 166, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    doc["beside"] = {
        **{a: {"reported": "never judged", **report(r)} for a, r in (extra.get("beside") or {}).items()},
        "skipped": extra.get("skipped"),
        "readings": extra.get("readings"),
    }
    return doc


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`)."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 166, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
