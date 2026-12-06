"""Item 113: manage's short-leg buy-back on a SPY condor: less drawdown for what it gives up?

The declaration is research/edge-hypotheses-plan.md section 113; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

manage's `legs.short_take_profit` buys back a short leg that has given up 80% of its premium, with the
wing that only protected it, while the rest of the trade stays open. This study asks whether that does
better than leaving the leg in place, on the same trades, judged on efficiency: the mean session net
over the drawdown, the drawdown itself, a paired bootstrap of the two, and its own net at stress. Net
over buying power is reported: see `judge`.

- The trades: on each standard SPY monthly in `SPY-monthly-1545.db`, a one-lot iron condor opened at
  the 15:45 ET mark of the stored session 45 to 48 days before the expiry, nearest 45: the
  out-of-the-money call and put nearest 16 delta, long wings at the listed strike nearest 1% of the
  entry spot beyond each short.
- `leave`: manage's whole-trade credit rules as shipped: the stop at a loss of 1x the credit (half the
  max loss where smaller), the 50% take profit, the 21-DTE time exit (a close: a roll is not modelled).
- `buyback`: `leave` plus the leg rule at 80%; `buyback-70` and `buyback-90` (the neighbors, reported
  in the design only) at 70% and 90%.
- Each arm is marked at every stored session's 15:45 mid; a session's net is the change in the
  position's mid value less the fees and slippage paid that session, and a session with nothing open
  counts zero.

- `study`: one run over the whole store, cut at 2022-01-01. The design is judged by `EFFICIENCY`; the
  holdout is read (judged and reported) only after a design pass.
- `study --smoke`: 2017's expiries, never a verdict: it shows every arm trading and the leg rule firing.
"""

from __future__ import annotations

import argparse
import json
import math
import numbers
import random
import sqlite3
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import calendar as cal
from cherrypick.core import fees, jsonio, killcriteria, treasury
from cherrypick.core import progress as core_progress
from cherrypick.core import stats as core_stats
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import calendars as kit_calendars
from cherrypick.backtest.study import rule as kit_rule

ITEM = 113

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars, reported for each arm on each part the verdict read, never judged. A condor
#: enters near delta-neutral, so the delta bar does not apply. The judged rule is `EFFICIENCY`.
RULE = {
    "t_bar": 2.0,
    "min_n": 40,
    "holdout_min_n": 40,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 113},
    "delta": False,
    "splits": ["2022-01-01"],
}

#: The judged rule, fixed by the declaration before any run.
EFFICIENCY = {
    "min_trades": 40,  # condors entered in the window; fewer = no verdict
    "min_fires": 10,  # condors on which `buyback` bought a leg back; fewer = no verdict
    "max_missing_share": 0.05,  # trading days the store lacks, beyond which = no verdict
    "horizon": 252,  # sessions in the drawdown bootstrap's path: a year
    "mean_block": 21,  # the stationary bootstrap's mean block in sessions: about one condor's life
    "resamples": 10_000,
    "seed": 113,
    "paired_draws": 2_000,
    "paired_share": 0.95,
    "pass_stress": 1.5,
}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`. The store is
#: already on disk (`fetch_spy_monthly_1545.py`), so there is nothing to fetch: the smoke, then the run.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

SYMBOL = "SPY"
STORE = "SPY-monthly-1545.db"
ENTRY_DTE = 45
ENTRY_SLACK = 3
TARGET_DELTA = 0.16
WING_SHARE = 0.01
TAKE_PROFIT = 0.50  # manage's credit.take_profit.capture
STOP_MULTIPLE = 1.0  # manage's credit.stop.loss_multiple_of_credit
STOP_FALLBACK = 0.50  # manage's credit.stop.fallback_max_loss_fraction
TIME_EXIT_DTE = 21  # manage's credit.time_exit.dte
CAPTURE = 0.80  # manage's legs.short_take_profit.capture
LEAVE, BUYBACK = "leave", "buyback"
NEIGHBORS = {"buyback-70": 0.70, "buyback-90": 0.90}
ARMS = {LEAVE: None, BUYBACK: CAPTURE, **NEIGHBORS}
SPLIT = "2022-01-01"
DESIGN_FROM = "2017-01-01"
SMOKE_YEAR = 2017
STRESS_COSTS = {"tastytrade_costs": {"slippage_frac_of_spread": 0.25}}
TAIL_SHARE = 0.05
RATE_STALE_DAYS = 10

Chain = dict  # {(strike, right): (bid, ask, delta)}


# ------------------------------------------------------------------------------------------------
# The trade. Pure.


def two_sided(q) -> bool:
    """A (bid, ask, delta) store quote with both sides: a zero bid counts, a zero ask does not (unlike
    `core.legbars.two_sided`, which reads a recorded leg's bars)."""
    return q is not None and q[0] is not None and q[1] is not None and q[0] >= 0 and q[1] > 0 and q[1] >= q[0]


def mid(q) -> float:
    return (q[0] + q[1]) / 2.0


def entry_session(expiry: date, sessions: list[date]) -> date | None:
    """The stored session whose days to `expiry` are ENTRY_DTE to ENTRY_DTE + ENTRY_SLACK, the nearest
    to ENTRY_DTE (the kit's `entry_session`); None when none falls there."""
    got = kit_calendars.entry_session(
        [s.isoformat() for s in sessions], expiry.isoformat(), ENTRY_DTE, (ENTRY_DTE, ENTRY_DTE + ENTRY_SLACK)
    )
    return date.fromisoformat(got) if got else None


def pick_short(chain: Chain, right: str, spot: float) -> float | None:
    """The out-of-the-money listed strike whose |delta| is nearest TARGET_DELTA, two-sided only; on a
    tie the one further from spot."""
    best = None
    for (k, r), q in chain.items():
        if r != right or not two_sided(q) or q[2] is None:
            continue
        if (right == "C" and k <= spot) or (right == "P" and k >= spot):
            continue
        gap = abs(abs(q[2]) - TARGET_DELTA)
        if best is None or gap < best[0] or (gap == best[0] and abs(k - spot) > abs(best[1] - spot)):
            best = (gap, k)
    return best[1] if best else None


def pick_wing(chain: Chain, right: str, short: float, spot: float) -> float | None:
    """The two-sided listed strike beyond `short` nearest WING_SHARE of spot away from it."""
    want = short + WING_SHARE * spot if right == "C" else short - WING_SHARE * spot
    ks = [
        k
        for (k, r), q in chain.items()
        if r == right and two_sided(q) and ((k > short) if right == "C" else (k < short))
    ]
    return min(ks, key=lambda k: (abs(k - want), abs(k - short))) if ks else None


def build(chain: Chain, spot: float) -> list[tuple[int, str, float]] | None:
    """The condor as (quantity, right, strike): short put, short call, long put, long call."""
    kp, kc = pick_short(chain, "P", spot), pick_short(chain, "C", spot)
    if kp is None or kc is None:
        return None
    wp, wc = pick_wing(chain, "P", kp, spot), pick_wing(chain, "C", kc, spot)
    if wp is None or wc is None:
        return None
    return [(-1, "P", kp), (-1, "C", kc), (1, "P", wp), (1, "C", wc)]


def intrinsic(right: str, strike: float, spot: float) -> float:
    return max(spot - strike, 0.0) if right == "C" else max(strike - spot, 0.0)


def stop_level(credit: float, max_loss: float) -> float:
    """manage's credit.stop, per share: a loss of 1x the credit, or half the max loss when smaller."""
    stop = STOP_MULTIPLE * credit
    return STOP_FALLBACK * max_loss if max_loss < stop * 0.999 else stop


def max_loss_of(legs: list, credit: float) -> float:
    """A defined-risk position's max loss per share: its wider side's width less the net credit."""
    widths = []
    for qty, right, k in legs:
        if qty < 0:
            wing = [w for q, r, w in legs if q > 0 and r == right]
            if wing:
                widths.append(abs(wing[0] - k))
    return max(widths, default=0.0) - credit


def leg_fill(leg, q, entry_q, spot: float) -> dict:
    """The quote a leg closes at: its own when two-sided; otherwise adverse (a short at intrinsic plus
    its entry spread, a long at intrinsic less it, never below zero), as a zero-width quote."""
    qty, right, k = leg
    if two_sided(q):
        return {"bid": q[0], "ask": q[1], "forced": False}
    spread = entry_q[1] - entry_q[0]
    px = intrinsic(right, k, spot) + spread if qty < 0 else max(0.0, intrinsic(right, k, spot) - spread)
    return {"bid": px, "ask": px, "forced": True}


def costs(quotes: list[dict], legs: list, opening: bool) -> tuple[float, float, float]:
    """(fees, slippage, slippage at the stress) in dollars to open or close `legs` at `quotes`, one
    contract each. Fees are core's schedule (the open commission only when opening); slippage the
    suite's model over the two-sided quotes (a forced leg already sits at its adverse price)."""
    sells = sum(1 for q, _, _ in legs if q < 0) if opening else sum(1 for q, _, _ in legs if q > 0)
    fee_of = fees.ic_open_fee if opening else fees.ic_close_fee
    fee = fee_of(SYMBOL, 1, legs=len(legs), sell_legs=sells, ndigits=4)
    real = [{"bid": q["bid"], "ask": q["ask"]} for q in quotes if not q.get("forced")]
    if not real:
        return fee, 0.0, 0.0
    return fee, fees.slippage_dollars(real, 1, {}), fees.slippage_dollars(real, 1, STRESS_COSTS)


def bought_back(open_legs: list, entry_mid: dict, last: dict, capture: float) -> list:
    """The legs the leg rule closes: each open short whose mid has given up `capture` of its entry mid,
    with the wing on its side (a condor holds one short and its wing a side). Empty when none is
    captured, or when the captured shorts are all that is open (manage fires only while another leg
    is held). Both shorts captured at once closes all four legs, which ends the condor."""
    done = [
        leg
        for leg in open_legs
        if leg[0] < 0 and (entry_mid[leg[1:]] - last[leg[1:]]) / entry_mid[leg[1:]] >= capture
    ]
    if not done or len(done) >= len(open_legs):
        return []
    sides = {leg[1] for leg in done}
    return done + [leg for leg in open_legs if leg[0] > 0 and leg[1] in sides]


def simulate(sessions: dict[date, tuple[float, Chain]], expiry: date, capture: float | None,
             legs: list, start: date) -> dict | None:  # fmt: skip
    """One arm on one condor: its session rows and its trade record, or None when the store's marks
    end before the time exit. `capture` is the leg rule's threshold; None turns it off (`leave`).

    On each mark after the entry, in manage's order (a whole-trade close outranks a leg close): the
    21-DTE time exit, the stop, the take profit, then the leg rule. The whole-trade rules read the
    chain as manage does: the credit is the net cash taken in so far (the entry less any buy-back), at
    mid, and the max loss the open legs' wider side less it. A leg without a two-sided quote keeps its
    last mid for the session's value, and no trigger is read that session but the time exit."""
    spot0, chain0 = sessions[start]
    entry_q = {(r, k): chain0[(k, r)] for _, r, k in legs}
    entry_mid = {(r, k): mid(entry_q[(r, k)]) for _, r, k in legs}
    open_legs = list(legs)
    credit = sum(-q * entry_mid[(r, k)] for q, r, k in legs)  # per share, net cash so far
    quotes0 = [{"bid": entry_q[(r, k)][0], "ask": entry_q[(r, k)][1]} for _, r, k in legs]
    fee_open, slip_open, slip_open_x = costs(quotes0, legs, True)
    last = dict(entry_mid)
    value = -credit  # the open legs' value at mid, per share (negative: a liability)
    bp0 = max_loss_of(legs, credit) * 100.0
    slip_paid = slip_open
    out_rows = [{"day": start, "net": -(fee_open + slip_open), "fees": fee_open,
                 "stress_extra": slip_open_x - slip_open, "bp": bp0}]  # fmt: skip
    fired, reason, exit_day, forced = [], None, None, 0
    for d in sorted(s for s in sessions if s > start):
        spot, chain = sessions[d]
        quotes = {(r, k): chain.get((k, r)) for _, r, k in open_legs}
        whole = all(two_sided(q) for q in quotes.values())
        for key, q in quotes.items():
            if two_sided(q):
                last[key] = mid(q)
        new_value = sum(q * last[(r, k)] for q, r, k in open_legs)
        day_net = (new_value - value) * 100.0
        value = new_value
        day_fees = day_slip = day_slip_x = 0.0
        cost_now = -value  # what buying the open legs back costs at mid
        dte = (expiry - d).days
        close_all, close_some = None, []
        if dte <= TIME_EXIT_DTE:
            close_all = "time_exit"
        elif whole:
            loss = cost_now - credit
            if loss >= stop_level(credit, max_loss_of(open_legs, credit)):
                close_all = "stop"
            elif credit > 0 and (credit - cost_now) / credit >= TAKE_PROFIT:
                close_all = "take_profit"
            elif capture is not None:
                close_some = bought_back(open_legs, entry_mid, last, capture)
        closing = list(open_legs) if close_all else close_some
        if closing:
            fills = [leg_fill(leg, quotes[(leg[1], leg[2])], entry_q[(leg[1], leg[2])], spot or spot0)
                     for leg in closing]  # fmt: skip
            forced += sum(1 for f in fills if f["forced"])
            # A forced leg's price differs from the mark carried: book the difference this session.
            paid = sum(-leg[0] * (f["bid"] + f["ask"]) / 2 for leg, f in zip(closing, fills, strict=True))
            carried = sum(-leg[0] * last[(leg[1], leg[2])] for leg in closing)
            day_net -= (paid - carried) * 100.0
            day_fees, day_slip, day_slip_x = costs(fills, closing, False)
            credit -= paid
            value += carried
            open_legs = [leg for leg in open_legs if leg not in closing]
            if not close_all:
                fired.append({"day": d.isoformat(), "legs": [f"{r}{k:g}" for _, r, k in closing],
                              "paid": paid, "dte": dte})  # fmt: skip
        bp = max_loss_of(open_legs, credit) * 100.0 if open_legs else 0.0
        slip_paid += day_slip
        out_rows.append({"day": d, "net": day_net - day_fees - day_slip, "fees": day_fees,
                         "stress_extra": day_slip_x - day_slip, "bp": bp})  # fmt: skip
        # A leg close that leaves nothing open (both shorts captured, or the last side's) ends the trade.
        if close_all or not open_legs:
            reason, exit_day = close_all or "legs_closed", d
            break
    if reason is None:
        return None
    return {
        "rows": out_rows,
        "trade": {
            "net": sum(r["net"] for r in out_rows),
            "fees": sum(r["fees"] for r in out_rows),
            "slippage": slip_paid,
            "reason": reason,
            "exit": exit_day.isoformat(),
            "fired": fired,
            "forced_legs": forced,
            "bp": bp0,
        },
    }


def condor(sessions: dict[date, tuple[float, Chain]], expiry: date) -> tuple[dict | None, str | None]:
    """Every arm on one expiry's condor, or (None, why)."""
    days = sorted(sessions)
    start = entry_session(expiry, days)
    if start is None:
        return None, "no_entry_session"
    spot, chain = sessions[start]
    if not spot:
        return None, "no_spot"
    legs = build(chain, spot)
    if legs is None:
        return None, "no_legs"
    if sum(-q * mid(chain[(k, r)]) for q, r, k in legs) <= 0:
        return None, "no_credit"
    arms = {}
    for arm, capture in ARMS.items():
        got = simulate(sessions, expiry, capture, legs, start)
        if got is None:
            return None, "no_exit_mark"
        arms[arm] = got
    return {
        "expiry": expiry.isoformat(),
        "entry": start.isoformat(),
        "entry_dte": (expiry - start).days,
        "spot": spot,
        "legs": [f"{q:+d} {r}{k:g}" for q, r, k in legs],
        "arms": arms,
    }, None


# ------------------------------------------------------------------------------------------------
# The judge. Pure.


def window_of(day: str) -> str:
    return "design" if day < SPLIT else "holdout"


def is_session(d: date) -> bool:
    """A day this study marks: a full trading day. A half day closes at 13:00 ET, before the 15:45
    mark, and is not tradeable: nothing enters, marks or exits on one."""
    return cal.is_trading_day(d) and not cal.is_early_close(d)


def trading_days(start: str, end: str) -> list[str]:
    """The sessions (`is_session`) from `start` to `end`, both included."""
    d, stop, out = date.fromisoformat(start), date.fromisoformat(end), []
    while d <= stop:
        if is_session(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def series(condors: list[dict], arm: str, days: list[str]) -> list[dict]:
    """One row per trading day in `days`: the arm's book that day (every condor's session rows summed;
    zero with nothing open)."""
    book = {d: {"date": d, "net": 0.0, "fees": 0.0, "stress_extra": 0.0, "bp": 0.0, "open": 0} for d in days}
    for c in condors:
        for r in c["arms"][arm]["rows"]:
            row = book.get(r["day"].isoformat())
            if row is None:
                continue
            row["net"] += r["net"]
            row["fees"] += r["fees"]
            row["stress_extra"] += r["stress_extra"]
            row["bp"] += r["bp"]
            row["open"] += 1
    return [book[d] for d in days]


def drawdown_p99(nets: list[float], rule: dict) -> float | None:
    """The 99th percentile of the worst fall over a `horizon`-session path, from the stationary
    bootstrap of whole sessions (mean block `mean_block`, so a condor's life stays together)."""
    if len(nets) < rule["horizon"]:
        return None
    rng = random.Random(rule["seed"])
    dds = []
    for _ in range(rule["resamples"]):
        idx = core_stats.stationary_indices(len(nets), rule["mean_block"], rng, length=rule["horizon"])
        dds.append(killcriteria.drawdown_and_streak([nets[i] for i in idx])[0])
    dds.sort()
    return dds[min(len(dds) - 1, math.ceil(0.99 * len(dds)) - 1)]


def ratio(mean: float, dd: float | None) -> float | None:
    if dd:
        return mean / dd
    if dd is None:
        return None
    return math.inf if mean > 0 else None


def efficiency(nets: list[float], rule: dict) -> dict:
    if len(nets) < rule["horizon"]:
        return {"insufficient": True, "n": len(nets)}
    p99 = drawdown_p99(nets, rule)
    mean = statistics.fmean(nets)
    return {"n": len(nets), "mean_net": mean, "drawdown_p99": p99, "mean_over_dd": ratio(mean, p99)}


def better(a, b, *, tie: bool) -> bool:
    """Whether efficiency `a` beats `b`, each (mean, mean over drawdown): only a path that earns can
    win, and one that earns beats one that does not (item 111's ordering)."""
    (ma, ra), (mb, rb) = a, b
    if ma is None or ma <= 0 or ra is None:
        return False
    if mb is None or mb <= 0:
        return True
    if rb is None:
        return False
    return ra >= rb if tie else ra > rb


def path_efficiency(nets: list[float]):
    if not nets:
        return None
    dd, _ = killcriteria.drawdown_and_streak(nets)
    mean = statistics.fmean(nets)
    return mean, ratio(mean, dd)


def paired_shares(arms: dict[str, list[float]], base: list[float], rule: dict) -> dict[str, dict]:
    """For each arm, the share of paired draws in which its path efficiency strictly beats `base`'s.
    Each draw is one path of the window's length on the same session indices for every arm and the
    base (the stationary bootstrap at `mean_block`, seeded), so the draws and the base's efficiency on
    each are computed once for all arms."""
    n = len(base)
    if any(len(a) != n for a in arms.values()):
        raise ValueError("the arms must cover the same sessions")
    if n == 0:
        return {name: {"draws": rule["paired_draws"], "share": None} for name in arms}
    rng = random.Random(rule["seed"])
    wins = dict.fromkeys(arms, 0)
    for _ in range(rule["paired_draws"]):
        idx = core_stats.stationary_indices(n, rule["mean_block"], rng, length=n)
        b = path_efficiency([base[i] for i in idx])
        for name, a in arms.items():
            wins[name] += better(path_efficiency([a[i] for i in idx]), b, tie=False)
    return {name: {"draws": rule["paired_draws"], "share": round(w / rule["paired_draws"], 4)}
            for name, w in wins.items()}  # fmt: skip


def net_over_bp(rows: list[dict]) -> float | None:
    held = sum(r["bp"] for r in rows)
    return sum(r["net"] for r in rows) / held if held > 0 else None


def own(rows: list[dict], rule: dict) -> dict:
    nets = [r["net"] for r in rows]
    stressed_costs = [(rule["pass_stress"] - 1) * r["fees"] + r["stress_extra"] for r in rows]
    stress_mean = statistics.fmean(n - c for n, c in zip(nets, stressed_costs, strict=True)) if nets else None
    return {
        "sessions": len(nets),
        "mean_net": statistics.fmean(nets) if nets else None,
        "mean_at_stress": stress_mean,
        "survives_stress": stress_mean is not None and stress_mean > 0,
        "net_over_bp": net_over_bp(rows),
        "efficiency": efficiency(nets, rule),
    }


def halves(rows: list[dict], rule: dict) -> dict:
    mid_i = len(rows) // 2
    return {"first": efficiency([r["net"] for r in rows[:mid_i]], rule),
            "second": efficiency([r["net"] for r in rows[mid_i:]], rule)}  # fmt: skip


def _point(block: dict):
    if block.get("insufficient"):
        return None, None
    return block.get("mean_net"), block.get("mean_over_dd")


def has_nan(obj) -> bool:
    if isinstance(obj, dict):
        return any(has_nan(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return any(has_nan(v) for v in obj)
    return isinstance(obj, numbers.Real) and not isinstance(obj, bool) and math.isnan(obj)


def judge(arm: dict, base: dict, counts: dict, rule: dict, *, split_halves: bool) -> dict:
    """`buyback` against `leave` on one window, all must hold:
    - its mean session net over its 99th-percentile drawdown at least `leave`'s (only an arm that earns
      can win);
    - its 99th-percentile drawdown below `leave`'s;
    - the paired bootstrap: its path efficiency strictly ahead in at least `paired_share` of the draws;
    - in the design, the first check in each time-half;
    - its own mean session net above zero, and still above zero at `pass_stress` times its fees with a
      quarter of each quote's spread as slippage.
    Net over buying power is reported, not judged: a buy-back lowers the credit the remaining side holds,
    which raises that side's max loss, so `buyback` holds at least `leave`'s buying power on every
    session and the ratio could pass only by out-earning `leave` in dollars, a bar the user declined.
    No verdict: fewer than `min_trades` condors or `min_fires` buy-backs; more than `max_missing_share`
    of the trading days missing from the store; neither arm earning (efficiency cannot order two arms
    that lose: the paired difference and the tails are reported instead); a figure that is not a
    number."""
    if counts["trades"] < rule["min_trades"]:
        return {"verdict": "no verdict", "why": f"{counts['trades']} condors < {rule['min_trades']}"}
    if counts["fires"] < rule["min_fires"]:
        return {"verdict": "no verdict", "why": f"{counts['fires']} buy-backs < {rule['min_fires']}"}
    if counts["missing_share"] > rule["max_missing_share"]:
        return {
            "verdict": "no verdict",
            "why": f"{counts['missing_share']:.2%} of the trading days not stored",
        }
    read = [arm["own"], base["own"], arm.get("paired") or {}]
    if split_halves:
        read += [arm["halves"], base["halves"]]
    if any(has_nan(b) for b in read):
        return {"verdict": "no verdict", "why": "a compared figure is not a number"}
    ae, be = arm["own"]["efficiency"], base["own"]["efficiency"]
    if (ae.get("mean_net") or 0) <= 0 and (be.get("mean_net") or 0) <= 0:
        return {"verdict": "no verdict", "why": "neither arm earns, so efficiency cannot order them"}
    a_dd, b_dd = ae.get("drawdown_p99"), be.get("drawdown_p99")
    checks = {
        "efficiency_at_least_leave": better(_point(ae), _point(be), tie=True),
        "drawdown_below_leave": a_dd is not None and b_dd is not None and a_dd < b_dd,
        "paired_share_at_bar": (arm["paired"]["share"] or 0) >= rule["paired_share"],
        "own_mean_positive": (arm["own"]["mean_net"] or 0) > 0,
        "own_survives_stress": bool(arm["own"]["survives_stress"]),
    }
    if split_halves:
        checks["efficiency_at_least_leave_each_half"] = all(
            better(_point(arm["halves"][h]), _point(base["halves"][h]), tie=True) for h in ("first", "second")
        )
    return {"verdict": "pass" if all(checks.values()) else "fail", "checks": checks}


def tail(values: list[float]) -> float | None:
    if not values:
        return None
    k = max(1, int(math.floor(TAIL_SHARE * len(values))))
    return statistics.fmean(sorted(values)[:k])


def t_of(xs: list[float]) -> float | None:
    mean, sd = core_stats.mean_sd(xs)
    return mean / (sd / math.sqrt(len(xs))) if sd else None


def trade_reading(condors: list[dict], arm: str) -> dict:
    """Per-trade figures beside the verdict: the arm's own, and against `leave` on the same condors,
    overall and on the condors where the arm bought a leg back (the only ones it can change)."""
    nets = [c["arms"][arm]["trade"]["net"] for c in condors]
    out = {
        "trades": len(nets),
        "mean_net": statistics.fmean(nets) if nets else None,
        "worst": min(nets) if nets else None,
        "worst_5pct_mean": tail(nets),
        "win_share": statistics.fmean(1.0 if x > 0 else 0.0 for x in nets) if nets else None,
        "exits": {
            r: sum(1 for c in condors if c["arms"][arm]["trade"]["reason"] == r)
            for r in ("time_exit", "stop", "take_profit", "legs_closed")
        },  # fmt: skip
        "forced_legs": sum(c["arms"][arm]["trade"]["forced_legs"] for c in condors),
    }
    if arm != LEAVE:

        def trade(c, a=arm):
            return c["arms"][a]["trade"]

        fired = [c for c in condors if trade(c)["fired"]]
        diffs = [trade(c)["net"] - trade(c, LEAVE)["net"] for c in condors]
        fd = [trade(c)["net"] - trade(c, LEAVE)["net"] for c in fired]
        out["against_leave"] = {
            "mean_diff": statistics.fmean(diffs) if diffs else None,
            "t": t_of(diffs),
            "fired": len(fired),
            "fired_mean_diff": statistics.fmean(fd) if fd else None,
            "fired_better": sum(1 for x in fd if x > 0),
            "fired_worse": sum(1 for x in fd if x < 0),
            "fired_when_leave_lost": sum(1 for c in fired if trade(c, LEAVE)["net"] < 0),
            "fired_diff_when_leave_lost": [
                x for c, x in zip(fired, fd, strict=True) if trade(c, LEAVE)["net"] < 0
            ],
            "exits_changed": sum(1 for c in fired if trade(c)["reason"] != trade(c, LEAVE)["reason"]),
        }
    return out


def analyze(condors: list[dict], days: list[str], stored: set[str], arms: list[str], rule: dict, *,
            split_halves: bool, rep: core_progress.Reporter) -> dict:  # fmt: skip
    """The judged and reported blocks for one window's condors."""
    rows = {a: series(condors, a, days) for a in arms}
    missing = sum(1 for d in days if d not in stored)
    nets = {a: [r["net"] for r in rows[a]] for a in arms}
    paired = paired_shares({a: nets[a] for a in arms if a != LEAVE}, nets[LEAVE], rule)
    rep.split("arms", [SYMBOL] * len(arms), unit="arms")
    blocks = {}
    for a in arms:
        b = {"own": own(rows[a], rule), "trades": trade_reading(condors, a)}
        if split_halves:
            b["halves"] = halves(rows[a], rule)
        if a != LEAVE:
            b["paired"] = paired[a]
        blocks[a] = b
        rep.advance("arms", key=SYMBOL, current=a)
    counts = {
        "trades": len(condors),
        "fires": sum(1 for c in condors if c["arms"][BUYBACK]["trade"]["fired"]),
        "missing_share": missing / len(days) if days else 1.0,
        "trading_days": len(days),
        "stored_days": len(days) - missing,
    }
    blocks[BUYBACK].update(judge(blocks[BUYBACK], blocks[LEAVE], counts, rule, split_halves=split_halves))
    return {"arms": blocks, "counts": counts, "verdict": blocks[BUYBACK]["verdict"]}


def kit_rows(condors: list[dict], arm: str, rate) -> list[dict]:
    """The kit's rows, one a condor: its entry date, net, the buying power it held at entry, the days
    it was open and the bill rate on its entry day."""
    return [
        {
            "date": c["entry"],
            "net": c["arms"][arm]["trade"]["net"],
            "bp": c["arms"][arm]["trade"]["bp"],
            "days": (
                date.fromisoformat(c["arms"][arm]["trade"]["exit"]) - date.fromisoformat(c["entry"])
            ).days,
            "rate": rate(c["entry"]),
        }
        for c in condors
    ]


class NoRate(LookupError):
    """No Treasury 3-month yield close enough before a session."""


def rate_reader():
    """The bill rate on a day: the Treasury 3-month yield at most RATE_STALE_DAYS before it (as item
    111's script reads it)."""
    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > RATE_STALE_DAYS:
                raise NoRate(f"no Treasury 3-month yield within {RATE_STALE_DAYS} days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def kit_bars(condors: list[dict], rate, splits: list[str]) -> dict:
    """The kit's three bars on `leave` and `buyback`, reported only: a missing bill reads unavailable."""
    try:
        kit = {a: kit_rows(condors, a, rate) for a in (LEAVE, BUYBACK)}
        return kit_rule.evaluate({**RULE, "splits": splits}, kit)
    except NoRate as exc:
        return {"unavailable": str(exc)}


def finite(obj):
    """`obj` with every infinite float written as a string, so the file stays strict JSON."""
    if isinstance(obj, dict):
        return {k: finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [finite(v) for v in obj]
    if isinstance(obj, float) and math.isinf(obj):
        return "inf" if obj > 0 else "-inf"
    return obj


# ------------------------------------------------------------------------------------------------
# The store.


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item113"
    d.mkdir(parents=True, exist_ok=True)
    return d


def store() -> sqlite3.Connection:
    from cherrypick.backtest import paths
    from cherrypick.backtest import settings as _settings

    path = paths.vendor_dir(_settings.load()) / STORE
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def expiries(conn) -> list[date]:
    return sorted(date.fromisoformat(e) for (e,) in conn.execute("SELECT DISTINCT expiration FROM quotes"))


def load_expiry(conn, expiry: date) -> dict[date, tuple[float, Chain]]:
    """{session: (spot, chain)} for one expiry, full trading days only (`is_session`): the vendor answers
    a non-trading day with a placeholder market that would mark a position at a ruinous loss, and a
    half day closes before the 15:45 mark."""
    out: dict[date, tuple[float, Chain]] = {}
    for day, k, r, b, a, dl, u in conn.execute(
        "SELECT day, strike, right, bid, ask, delta, underlying FROM quotes WHERE expiration = ?",
        (expiry.isoformat(),),
    ):
        d = date.fromisoformat(day[:10])
        if not is_session(d):
            continue
        spot, chain = out.get(d, (u, {}))
        chain[(float(k), str(r).upper()[:1])] = (b, a, dl)
        out[d] = (spot if spot is not None else u, chain)
    return out


def stored_days(conn) -> set[str]:
    return {d[:10] for (d,) in conn.execute("SELECT DISTINCT day FROM quotes")}


def fingerprint(read: list[tuple[str, int]]) -> dict:
    """What the run read: the expiries and their quote rows as counts, and a hash of them (never a
    price), so the reproduce step can tell a store that grew from a change of code."""
    return {"method": "read", "store": STORE, "expiries": len(read), "rows": sum(n for _, n in read),
            "sha256": jsonio.canonical_sha256(sorted(read))}  # fmt: skip


def run_all(conn, rep: core_progress.Reporter, years: tuple[int, int] | None = None):
    exps = [e for e in expiries(conn) if years is None or years[0] <= e.year <= years[1]]
    condors, drops, read = [], {}, []
    rep.split("expiries", [SYMBOL] * len(exps), unit="expiries")
    for exp in exps:
        sessions = load_expiry(conn, exp)
        read.append((exp.isoformat(), sum(len(ch) for _, ch in sessions.values())))
        c, why = condor(sessions, exp)
        if c is None:
            drops[why] = drops.get(why, 0) + 1
        elif c["entry"] >= DESIGN_FROM:
            condors.append(c)
        rep.advance("expiries", key=SYMBOL, current=exp.isoformat())
    return condors, drops, read


# ------------------------------------------------------------------------------------------------
# The steps.


def window_days(condors: list[dict], window: str, last_stored: str) -> list[str]:
    """The window's trading days: the design from its start to the day before the split; the holdout
    from the split through the last day the store holds. A condor entered before the split is the
    design's even where it runs past it, so the design reaches the last such condor's exit."""
    if window == "design":
        ends = [c["arms"][a]["trade"]["exit"] for c in condors for a in ARMS]
        end = max([(date.fromisoformat(SPLIT) - timedelta(days=1)).isoformat(), *ends])
        return trading_days(DESIGN_FROM, end)
    return trading_days(SPLIT, last_stored)


def in_window(condors: list[dict], window: str) -> list[dict]:
    return [c for c in condors if window_of(c["entry"]) == window]


def results_doc(condors: list[dict], drops: dict, read: list, stored: set[str], rule: dict,
                rep: core_progress.Reporter, *, smoke: bool, rate) -> dict:  # fmt: skip
    """The result file's body for one run's condors. The design is judged; the holdout is analyzed,
    and its rows reach the kit's bars, only after a design pass. Verdict words are the kit's."""
    doc: dict = {
        "licence": "derived from licensed vendor data: never commit or publish",
        "item": ITEM,
        "rule": rule,
        "drops": drops,
        "inputs": fingerprint(read),
    }
    if smoke:
        days = trading_days(f"{SMOKE_YEAR}-01-01", f"{SMOKE_YEAR}-12-31")
        rows = {a: series(condors, a, days) for a in ARMS}
        doc.update({
            "smoke": True,
            "verdict": "smoke",
            "arms": {a: {"n": len(condors), "trades": trade_reading(condors, a),
                         "sessions_open": sum(1 for r in rows[a] if r["open"])} for a in ARMS},
            "fires": sum(1 for c in condors if c["arms"][BUYBACK]["trade"]["fired"]),
        })  # fmt: skip
        return doc
    last_stored = max(stored)
    design = in_window(condors, "design")
    days = window_days(design, "design", last_stored)
    doc["design"] = analyze(design, days, stored, list(ARMS), rule, split_halves=True, rep=rep)
    passed = doc["design"]["verdict"] == "pass"
    if passed:
        hold = in_window(condors, "holdout")
        doc["holdout"] = analyze(hold, window_days(hold, "holdout", last_stored), stored, [LEAVE, BUYBACK],
                                 rule, split_halves=False, rep=rep)  # fmt: skip
        word = doc["holdout"]["verdict"]
    else:
        doc["holdout"] = {"verdict": kit_rule.NOT_READ, "why": "no design pass"}
        word = doc["design"]["verdict"]
    doc["verdict"] = {BUYBACK: word}
    read_rows = condors if passed else design
    doc["kit_bars_reported"] = kit_bars(read_rows, rate, RULE["splits"] if passed else [])
    doc["arms"] = {a: {"n": len(read_rows)} for a in (LEAVE, BUYBACK)}
    return doc


def cmd_study(args) -> int:
    rule = EFFICIENCY
    conn = store()
    job = "item113-smoke" if args.smoke else "item113-study"
    try:
        with core_progress.Reporter(job) as rep:
            condors, drops, read = run_all(conn, rep, (SMOKE_YEAR, SMOKE_YEAR) if args.smoke else None)
            stored = set() if args.smoke else stored_days(conn)  # the smoke judges nothing
            doc = results_doc(condors, drops, read, stored, rule, rep, smoke=args.smoke,
                              rate=rate_reader())  # fmt: skip
    finally:
        conn.close()
    name = "smoke.json" if args.smoke else "results.json"
    path = Path(args.out) if args.out else out_dir() / name
    write_text_atomic(path, json.dumps(finite(doc), indent=1, default=str, allow_nan=False))
    print(json.dumps({"written": str(path), "verdict": doc["verdict"]}))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("study")
    p.add_argument("--out", default=None)
    p.add_argument("--smoke", action="store_true", help=f"{SMOKE_YEAR}'s expiries, never a verdict")
    p.set_defaults(fn=cmd_study)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
