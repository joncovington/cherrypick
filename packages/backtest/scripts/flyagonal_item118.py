"""Item 118: the flyagonal, a call broken-wing butterfly above SPX and a put diagonal across a weekend.

The declaration is research/edge-hypotheses-plan.md section 118; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

**The rule.** Each week, on its first session (a Monday, or the next session when the Monday is a
holiday or an early close), at the 12:30 ET bar, open one unit on SPXW:

- the short expiry is the following week's weekly expiry (the Friday 11 days out, or the Thursday
  before a Friday holiday); the long expiry is the next session's expiry after it (the Monday). A week
  whose short or long expiry falls on an early close is not entered;
- two short calls at the call whose delta is nearest +0.39; one long call `LOWER_WING` of spot below
  them and one `UPPER_WING` above, each the listed strike nearest that point;
- one short put on the short expiry at the put whose delta is nearest -0.40, and one long put on the
  long expiry `PUT_GAP` of spot below it, the listed strike nearest that point and under the short.

Every leg must be quoted on both sides at entry, or the week is unpriced. Filled at mid plus core's
slippage (`fees.slippage_dollars`, the verdict fill since 2026-11-07) with core's fee schedule, under
`COSTS`, never the home config.

**The exit.** The position's maximum loss is its worst value at the short expiry, the long put taken
at its intrinsic value, less the entry cost: one number for the target and the buying power. At each
five-minute bar after entry where every leg is two-sided, the position is closed if closing it there
(at the same fill, with fees) nets at least `TARGET` of that loss. Otherwise it is closed at the
`EXIT_BAR` bar of the session three trading days before the short expiry (fifteen minutes before an
early close), or at the first later bar that prices every leg; a position no bar prices before the
short expiry's session is unpriced.

**The store.** The full set's intraday SPXW stores: an expiry 1 to 7 days out is read from the near
store (one-minute bars, read on the five-minute grid), 8 to 90 days out from the middle store (five
minutes). Each session reads only the expiries the plan names, at the bars it marks.

- `plan`: the weeks and their expiries (`{results}/plan.json`), from the calendar alone.
- `study`: one run over the whole history, judged by the declared RULE (the study kit's three bars,
  cut at its split), written to `{results}/results.json` as the kit's verdict block.
- `study --smoke`: the first `SMOKE_WEEKS` weeks, to `smoke.json`, never a verdict.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import calendar as cal
from cherrypick.core import chaindelta, fees, progress, robustness
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.fullset import MID_DAYS, NEAR_DAYS, weekly_expiry
from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = (
    {
        "on": "2026-12-06",
        "what": "The spot is the short expiry's put-call parity forward at the bar "
        "(core.chaindelta.forward_from_parity), not the median of the rows' underlying column.",
        "why": "The full set's chain stores leave the underlying column empty, so the smoke run found "
        "no spot and placed no week.",
        "decided": "the suite's method for these stores (automations IntradayChainHistory), put to the "
        "owner with the fix; no trade had been placed, so nothing was read",
        "before_read": True,
    },
)

#: The kit's three bars on the one judged arm, over one run cut at the backtest's holdout date.
RULE = {
    "t_bar": 2.0,
    "min_n": 150,
    "holdout_min_n": 40,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 118},
    "delta": True,
    "splits": ["2025-07-01"],
    # A part where more than this share of the weeks entered could not be priced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`. Nothing is
#: fetched: the full set's near and middle stores already hold the span and are refreshed nightly.
CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/plan.json"},
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

SYMBOL = "SPX"
ROOT = "SPXW"
WINDOW = {"from": "2020-01-06", "through": "2026-11-16"}
ARM = "placed"
ENTRY_BAR = "12:30"
EXIT_BAR = "15:45"
EXIT_SESSIONS_BEFORE = 3
STEP_MINUTES = 5
#: The legs, as Steve Ganz's 2026-11-30 trade placed them (SPY 734/740x2/747 calls, 726 put on the
#: Friday, 725 put on the Monday, spot 732.12): deltas from his screen, distances as shares of spot.
SHORT_CALL_DELTA = 0.39
SHORT_PUT_DELTA = 0.40
LOWER_WING = 0.0082
UPPER_WING = 0.0096
PUT_GAP = 0.0014
TARGET = 0.25
#: Core's cost defaults, stated so the home config cannot move a verdict.
COSTS: dict = {}
FILLS = ("model", "working", "mid")
VERDICT_FILL = "model"
#: Reported beside the verdict, never used to re-choose the declared setting. Each is the same week
#: entered the declared way but for the one change named.
VARIANTS = {
    "call_delta_0.34": {"call_delta": 0.34},
    "call_delta_0.44": {"call_delta": 0.44},
    "put_delta_0.35": {"put_delta": 0.35},
    "put_delta_0.45": {"put_delta": 0.45},
    "pct_of_spot": {"by_spot": True},
    "no_weekend": {"no_weekend": True},
    "no_target": {"target": None},
    "target_0.10": {"target": 0.10},
}
#: The placed trade's own distances from spot, for `pct_of_spot`: lower long, short calls, upper long,
#: short put (734, 740, 747 and 726 against 732.12).
BY_SPOT = (0.0026, 0.0108, 0.0203, -0.0084)
SMOKE_WEEKS = 12
RATE_STALE_DAYS = 10


# --------------------------------------------------------------------------- the calendar
def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _minutes(hhmm: str) -> int:
    h, _, m = hhmm.partition(":")
    return int(h) * 60 + int(m)


def entry_session(monday: date) -> date | None:
    """The week's entry: its Monday, or the next session that week when the Monday is a holiday or an
    early close; None when no session before the Friday qualifies."""
    for i in range(4):
        d = monday + timedelta(days=i)
        if cal.is_trading_day(d) and not cal.is_early_close(d):
            return d
    return None


def week(monday: date) -> dict | None:
    """One week's plan: entry, short and long expiries and the exit session, or None when the rule
    does not enter it (no entry session, or an expiry on an early close)."""
    entry = entry_session(monday)
    if entry is None:
        return None
    short = weekly_expiry(monday + timedelta(days=11))
    long = cal.next_trading_day(short)
    if cal.is_early_close(short) or cal.is_early_close(long):
        return None
    exit_day = short
    for _ in range(EXIT_SESSIONS_BEFORE):
        exit_day = cal.previous_trading_day(exit_day)
    if exit_day <= entry:
        return None
    return {
        "entry": entry.isoformat(),
        "short": short.isoformat(),
        "long": long.isoformat(),
        "exit": exit_day.isoformat(),
    }


def weeks(start: str, through: str) -> list[dict]:
    """Every week the rule enters from `start` whose whole life ends by `through` (its short expiry on
    or before it), so a run on a later day reads the same weeks."""
    d = date.fromisoformat(start)
    d -= timedelta(days=d.weekday())
    end = date.fromisoformat(through)
    out = []
    while d <= end:
        w = week(d)
        if w and start <= w["entry"] and w["short"] <= through:
            out.append(w)
        d += timedelta(days=7)
    return out


def exit_bar(day: date) -> str:
    """The time exit's bar: `EXIT_BAR`, or fifteen minutes before an early close."""
    close = _minutes(cal.session_close_hhmm(day))
    return min(EXIT_BAR, _hhmm(close - 15))


def marks(w: dict) -> list[tuple[str, str]]:
    """The (session, bar) marks a position is checked at, in order: every five-minute bar after entry
    through the session before the short expiry. The time exit is a mark among them."""
    out = []
    d = date.fromisoformat(w["entry"])
    last = cal.previous_trading_day(date.fromisoformat(w["short"]))
    while d <= last:
        close = _minutes(cal.session_close_hhmm(d))
        first = _minutes(ENTRY_BAR) + STEP_MINUTES if d.isoformat() == w["entry"] else 9 * 60 + 35
        for m in range(first, close, STEP_MINUTES):
            out.append((d.isoformat(), _hhmm(m)))
        d = cal.next_trading_day(d)
    return out


def store_for(session: str, expiry: str) -> str | None:
    """Which part holds `expiry` on `session`, by the full set's split: `near`, `mid`, or None."""
    days = (date.fromisoformat(expiry) - date.fromisoformat(session)).days
    if 1 <= days <= NEAR_DAYS:
        return "near"
    if MID_DAYS[0] <= days <= MID_DAYS[1]:
        return "mid"
    return None


# --------------------------------------------------------------------------- the store
QUOTES_SQL = (
    "SELECT strike, right, bid, ask, delta FROM intraday_chain_quotes "
    "WHERE symbol = ? AND session = ? AND expiration = ? AND bar = ?"
)


class Store:
    """The near and middle stores, read one (session, expiry, bar) at a time, only for the expiries the
    plan names. It counts what was read for the result's fingerprint."""

    def __init__(self, conns: dict, plan: list[dict]):
        self.conns = conns
        self.expiries = {e for w in plan for e in (w["short"], w["long"])}
        self.edges: dict = {}
        self.rows = 0
        self.keys = 0
        self.digest = hashlib.sha256()

    def chain(self, session: str, expiry: str, bar: str, strikes=None) -> dict:
        """{(strike, right): quote} at one bar; `strikes` narrows the read to the legs held."""
        if expiry not in self.expiries:
            raise KeyError(f"expiry {expiry} is not in the plan")
        part = store_for(session, expiry)
        if part is None:
            return {}
        sql, args = QUOTES_SQL, [ROOT, session, expiry, bar]
        if strikes is not None:
            ks = sorted(set(strikes))
            sql += f" AND strike IN ({','.join('?' * len(ks))})"
            args += ks
        out = {}
        for k, r, bid, ask, delta in self.conns[part].execute(sql, args):
            right = "C" if str(r).upper().startswith("C") else "P"
            out[(float(k), right)] = {"bid": bid, "ask": ask, "delta": delta}
        self.keys += 1
        self.rows += len(out)
        self.digest.update(f"{session}|{expiry}|{bar}|{len(out)};".encode())
        return out

    def beyond(self, session: str, expiry: str, bar: str, right: str, strike: float) -> bool:
        """Whether `strike` lies past the far out-of-the-money end of what the bar lists for `right`
        (above the highest call, below the lowest put). A bar that lists nothing is not beyond. Each
        edge is read once per bar, however many positions ask."""
        part = store_for(session, expiry)
        if part is None:
            return False
        key = (session, expiry, bar, right)
        if key not in self.edges:
            if self.edges and next(iter(self.edges))[::2] != (session, bar):
                self.edges.clear()
            agg = "MAX" if right == "C" else "MIN"
            sql = (
                f"SELECT {agg}(strike) FROM intraday_chain_quotes WHERE symbol = ? AND session = ? "
                "AND expiration = ? AND bar = ? AND right IN (?, ?)"
            )
            names = ("C", "CALL") if right == "C" else ("P", "PUT")
            self.edges[key] = (
                self.conns[part].execute(sql, (ROOT, session, expiry, bar, *names)).fetchone()[0]
            )
        edge = self.edges[key]
        if edge is None:
            return False
        return strike > edge if right == "C" else strike < edge

    def fingerprint(self) -> dict:
        return {"method": "read", "keys": self.keys, "rows": self.rows, "hash": self.digest.hexdigest()[:16]}


def two_sided(q: dict | None) -> bool:
    """Quoted on both sides, a zero bid allowed (a far long call can bid nothing)."""
    return (
        bool(q)
        and q["bid"] is not None
        and q["ask"] is not None
        and q["ask"] >= q["bid"] >= 0
        and q["ask"] > 0
    )


def spot_of(chain: dict) -> float | None:
    """The bar's spot: the expiry's put-call parity forward, F = K + C - P at the strike whose call and
    put mids are closest (the stores hold no underlying); None without a quoted pair."""
    return chaindelta.forward_from_parity(
        {"strike": k, "right": r, "bid": q["bid"], "ask": q["ask"]} for (k, r), q in chain.items()
    )


# --------------------------------------------------------------------------- the position
def nearest_delta(chain: dict, right: str, target: float, spot: float) -> float | None:
    """The two-sided out-of-the-money strike whose delta is nearest `target` (calls +, puts -); ties go
    to the strike further from spot."""
    best = None
    for (k, r), q in chain.items():
        if r != right or q.get("delta") is None or not two_sided(q):
            continue
        if (right == "C" and k < spot) or (right == "P" and k > spot):
            continue
        gap = abs(abs(q["delta"]) - target)
        key = (gap, -abs(k - spot))
        if best is None or key < best[0]:
            best = (key, k)
    return None if best is None else best[1]


def nearest_strike(chain: dict, right: str, point: float, *, below: float | None = None) -> float | None:
    """The two-sided strike nearest `point` (ties to the lower), under `below` when given."""
    ks = [k for (k, r), q in chain.items() if r == right and two_sided(q) and (below is None or k < below)]
    return min(ks, key=lambda k: (abs(k - point), k)) if ks else None


def build(w: dict, short_chain: dict, long_chain: dict, spot: float, v: dict) -> list[tuple] | None:
    """The legs as (expiry, right, strike, signed quantity), or None when a leg cannot be placed."""
    if v.get("by_spot"):
        lo, mid, up, sp = (
            nearest_strike(short_chain, r, spot * (1 + x)) for r, x in zip("CCCP", BY_SPOT, strict=True)
        )
    else:
        mid = nearest_delta(short_chain, "C", v.get("call_delta", SHORT_CALL_DELTA), spot)
        sp = nearest_delta(short_chain, "P", v.get("put_delta", SHORT_PUT_DELTA), spot)
        if mid is None or sp is None:
            return None
        lo = nearest_strike(short_chain, "C", mid - LOWER_WING * spot)
        up = nearest_strike(short_chain, "C", mid + UPPER_WING * spot)
    if None in (lo, mid, up, sp) or not lo < mid < up:
        return None
    put_chain, put_expiry = (short_chain, w["short"]) if v.get("no_weekend") else (long_chain, w["long"])
    lp = nearest_strike(put_chain, "P", sp - PUT_GAP * spot, below=sp)
    if lp is None:
        return None
    return [
        (w["short"], "C", lo, 1),
        (w["short"], "C", mid, -2),
        (w["short"], "C", up, 1),
        (w["short"], "P", sp, -1),
        (put_expiry, "P", lp, 1),
    ]


#: What a long leg beyond the bar's listed strikes is sold at: nothing.
BEYOND = {"bid": 0.0, "ask": 0.0, "delta": 0.0, "beyond": True}


def quotes_for(legs: list[tuple], chains: dict, beyond=None) -> list[dict] | None:
    """Each leg's quote from {expiry: chain}, or None unless every leg is two-sided. With `beyond`
    (expiry, right, strike -> bool), a missing long leg it says lies past the far end of the bar's
    listed strikes on its out-of-the-money side is taken at a zero bid: the store's strike range
    follows spot, so a far wing drops out of it in a large move, and pricing it at nothing keeps the
    week rather than leaving the worst weeks unpriced. A missing short leg leaves the bar unpriced."""
    qs = []
    for e, r, k, n in legs:
        q = chains.get(e, {}).get((k, r))
        if q is None and n > 0 and beyond is not None and beyond(e, r, k):
            q = BEYOND
        elif not two_sided(q):
            return None
        qs.append(q)
    return qs


def held_mid(legs: list[tuple], qs: list[dict]) -> float:
    """The position's value to its holder per share at mid."""
    return sum(n * (q["bid"] + q["ask"]) / 2 for (*_, n), q in zip(legs, qs, strict=True))


def touch(legs: list[tuple], qs: list[dict], *, opening: bool) -> float:
    """The value at the touch: an opening buy pays the ask on longs and takes the bid on shorts, a
    closing sale the other way round."""
    out = 0.0
    for (*_, n), q in zip(legs, qs, strict=True):
        side = ("ask" if n > 0 else "bid") if opening else ("bid" if n > 0 else "ask")
        out += n * q[side]
    return out


def leg_count(legs: list[tuple]) -> tuple[int, int]:
    """(contracts, sold contracts) for the fee schedule."""
    return sum(abs(n) for *_, n in legs), sum(-n for *_, n in legs if n < 0)


def fill(legs: list[tuple], qs: list[dict], how: str, *, opening: bool) -> tuple[float, float]:
    """(dollars paid to open, or received to close, before fees; fee). `model` is mid with core's
    slippage against the trader, `working` halfway to the touch, `mid` the mid."""
    contracts, sold = leg_count(legs)
    fee_of = fees.ic_open_fee if opening else fees.ic_close_fee
    fee = fee_of(SYMBOL, 1, legs=contracts, sell_legs=sold, ndigits=4)
    mid = held_mid(legs, qs) * 100
    if how == "model":
        per_contract = [q for (*_, n), q in zip(legs, qs, strict=True) for _ in range(abs(n))]
        slip = fees.slippage_dollars(per_contract, 1, COSTS, symbol=SYMBOL)
        return (mid + slip if opening else mid - slip), fee
    if how == "working":
        return (mid + touch(legs, qs, opening=opening) * 100) / 2, fee
    return mid, fee


def max_loss(legs: list[tuple], cost: float) -> float:
    """The worst loss in dollars at the short expiry, the long put at its intrinsic value, given the
    entry `cost` (debit positive, fees in). The payoff is piecewise linear, so its kinks and both ends
    decide it."""
    strikes = sorted({k for _, _, k, _ in legs})
    points = [0.0, *strikes, strikes[-1] * 2]

    def value(s: float) -> float:
        return sum(n * (max(s - k, 0.0) if r == "C" else max(k - s, 0.0)) for _, r, k, n in legs) * 100

    return max(0.0, cost - min(value(s) for s in points))


def position_delta(legs: list[tuple], qs: list[dict]) -> float:
    return sum(n * (q["delta"] or 0.0) * 100.0 for (*_, n), q in zip(legs, qs, strict=True))


# --------------------------------------------------------------------------- the replay
def replay_week(store: Store, w: dict, rep: progress.Reporter | None = None) -> dict | None:
    """One week: the declared position and each variant, opened at the entry bar and walked through the
    marks, each mark counted on `rep`. None when the declared position cannot be placed or priced."""
    short0 = store.chain(w["entry"], w["short"], ENTRY_BAR)
    long0 = store.chain(w["entry"], w["long"], ENTRY_BAR)
    spot = spot_of(short0)
    if spot is None:
        return None
    plans = {}
    for name, v in {"": {}, **VARIANTS}.items():
        legs = build(w, short0, long0, spot, v)
        qs = quotes_for(legs, {w["short"]: short0, w["long"]: long0}) if legs else None
        if qs is None:
            if name == "":
                return None
            continue
        plans[name] = {"legs": legs, "qs": qs, "target": v.get("target", TARGET)}
    strikes = {
        e: sorted({k for p in plans.values() for ee, _, k, _ in p["legs"] if ee == e})
        for e in (w["short"], w["long"])
    }
    opened = {}
    for name, p in plans.items():
        for how in FILLS if name == "" else (VERDICT_FILL,):
            paid, fee = fill(p["legs"], p["qs"], how, opening=True)
            cost = paid + fee
            loss = max_loss(p["legs"], cost)
            if loss <= 0 and (name, how) != ("", VERDICT_FILL):
                continue
            opened[(name, how)] = {"cost": cost, "loss": loss, "fee": fee, "paid": paid}
    stop = (w["exit"], exit_bar(date.fromisoformat(w["exit"])))
    closed: dict = {}
    ms = marks(w)
    if rep is not None:
        rep.phase("bars", total=len(ms), unit="bars")
    for session, bar in ms:
        if len(closed) == len(opened):
            break
        if rep is not None:
            rep.advance("bars", current=f"{session} {bar}")
        chains = {e: store.chain(session, e, bar, ks) for e, ks in strikes.items()}
        at_or_after_stop = (session, bar) >= stop
        for (name, how), o in opened.items():
            if (name, how) in closed:
                continue
            p = plans[name]
            qs = quotes_for(
                p["legs"], chains, beyond=lambda e, r, k, s=session, b=bar: store.beyond(s, e, b, r, k)
            )
            if qs is None:
                continue
            got, fee = fill(p["legs"], qs, how, opening=False)
            net = got - fee - o["cost"]
            exit_cost = held_mid(p["legs"], qs) * 100 - got + fee
            hit = p["target"] is not None and net >= p["target"] * o["loss"]
            if hit or at_or_after_stop:
                closed[(name, how)] = {
                    "net": round(net, 2),
                    "exit": session,
                    "bar": bar,
                    "how": "target" if hit else "time",
                    "s1": spot_of(chains[w["short"]]) or spot,
                    "exit_cost": exit_cost,
                }
    if ("", VERDICT_FILL) not in closed:
        return None
    base, legs, qs = opened[("", VERDICT_FILL)], plans[""]["legs"], plans[""]["qs"]
    out = closed[("", VERDICT_FILL)]
    entry_cost = base["paid"] - held_mid(legs, qs) * 100 + base["fee"]
    return {
        "spot": spot,
        "legs": [[e, r, k, n] for e, r, k, n in legs],
        "delta": round(position_delta(legs, qs), 2),
        "cost": round(base["cost"], 2),
        "loss": round(base["loss"], 2),
        # Both sides' slippage and fees, what `cost_stress` scales.
        "slip_fee": round(entry_cost + out.pop("exit_cost"), 2),
        "fills": {how: closed[("", how)]["net"] for how in FILLS if ("", how) in closed},
        "variants": {n: closed[(n, VERDICT_FILL)]["net"] for n in VARIANTS if (n, VERDICT_FILL) in closed},
        **out,
    }


def kit_row(w: dict, t: dict, rate: float) -> dict:
    """One trade as the kit reads it, with its financed delta (the control)."""
    days = max(1, (date.fromisoformat(t["exit"]) - date.fromisoformat(w["entry"])).days)
    return {
        "date": w["entry"],
        "net": t["net"],
        "cost": t["slip_fee"],
        "bp": t["loss"],
        "days": days,
        "rate": rate,
        "financed": ck.financed_delta(t["delta"], t["spot"], t["s1"], t["loss"], rate, days),
        "how": t["how"],
        "exit": t["exit"],
        "move": round(t["s1"] / t["spot"] - 1, 5),
        "bar": t["bar"],
        "fills": t["fills"],
        "variants": t["variants"],
    }


def trades(
    plan: list[dict], store: Store, rep: progress.Reporter, rate_of
) -> tuple[dict[str, list[dict]], dict]:
    """The declared arm's trades from one run over `plan`, and the kit's coverage counts (each week
    planned is eligible; one the replay cannot place or price is skipped)."""
    rows, skipped = [], []
    rep.split("sessions", [SYMBOL] * len(plan), unit="weeks")
    for w in plan:
        t = replay_week(store, w, rep)
        if t is None or t["loss"] <= 0:
            skipped.append(w["entry"])
        else:
            rows.append(kit_row(w, t, rate_of(w["entry"])))
        rep.advance("sessions", key=SYMBOL, current=w["entry"])
    coverage = {ARM: {"eligible": [w["entry"] for w in plan], "skipped": skipped}}
    return {ARM: rows}, coverage


# --------------------------------------------------------------------------- reporting
def _mean(xs: list[float]) -> float | None:
    return round(statistics.fmean(xs), 2) if xs else None


def by_move(rows: list[dict]) -> dict:
    """Mean net and count by the underlying's move from entry to exit: up, down, and the smallest and
    largest third by size."""
    ranked = sorted(rows, key=lambda r: abs(r["move"]))
    third = len(ranked) // 3
    groups = {
        "up": [r for r in rows if r["move"] > 0],
        "down": [r for r in rows if r["move"] < 0],
        "quiet_third": ranked[:third],
        "large_third": ranked[len(ranked) - third :] if third else [],
    }
    return {k: {"n": len(v), "mean_net": _mean([r["net"] for r in v])} for k, v in groups.items()}


def report(rows: list[dict]) -> dict:
    """What is reported beside the verdict for the rows a part's verdict read: the other fills, each
    variant on the same weeks, how trades closed, cost stress and the MDE. Never judged."""
    nets = [r["net"] for r in rows]
    variants = sorted({n for r in rows for n in r["variants"]})
    return {
        "n": len(rows),
        "mean_net": _mean(nets),
        "win_rate": round(sum(x > 0 for x in nets) / len(nets), 4) if nets else None,
        "mean_bp": _mean([r["bp"] for r in rows]),
        "mean_beyond_delta": _mean([r["net"] - r["financed"] for r in rows]),
        "closed_at_target": sum(r["how"] == "target" for r in rows),
        # Rivals 1 and 2: weeks SPX rose and fell between entry and exit, and the third of weeks with
        # the smallest and the largest move, each apart.
        "by_move": by_move(rows),
        "fills": {how: _mean([r["fills"][how] for r in rows if how in r["fills"]]) for how in FILLS},
        "variants": {
            n: {
                "n": len(pairs := [(r["variants"][n], r["net"]) for r in rows if n in r["variants"]]),
                "mean_net": _mean([a for a, _ in pairs]),
                "mean_paired_diff": _mean([a - b for a, b in pairs]),
            }
            for n in variants
        },
        "neighbourhood": {
            side: robustness.neighbourhood(
                {
                    declared: _mean(nets),
                    **{
                        x: _mean(
                            [
                                r["variants"][f"{side}_delta_{x}"]
                                for r in rows
                                if f"{side}_delta_{x}" in r["variants"]
                            ]
                        )
                        for x in xs
                    },
                },
                declared,
            )
            for side, declared, xs in (
                ("call", SHORT_CALL_DELTA, (0.34, 0.44)),
                ("put", SHORT_PUT_DELTA, (0.35, 0.45)),
            )
        },
        "cost_stress": robustness.cost_stress(nets, [r["cost"] for r in rows]) if rows else None,
        "mde": robustness.planned_mde([r["net"] - r["financed"] for r in rows], len(rows)) if rows else None,
    }


# --------------------------------------------------------------------------- the steps
def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item118"
    d.mkdir(parents=True, exist_ok=True)
    return d


def cmd_plan(args) -> int:
    path = Path(args.out) if args.out else out_dir() / "plan.json"
    plan = weeks(WINDOW["from"], WINDOW["through"])
    write_text_atomic(path, json.dumps({"weeks": plan}, indent=1))
    print(json.dumps({"written": str(path), "weeks": len(plan)}))
    return 0


def result_doc(arms: dict[str, list[dict]], coverage: dict) -> dict:
    """The result: the kit's verdict block judged by RULE with each arm's one-line `why`, the shape the
    queue records a verdict from (`cherrypick.core.studyresult`), and what is reported beside it."""
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 118, **block}
    # Everything reported beside the verdict covers only the parts each arm's verdict read.
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    # Year by year over the same parts, with the market each year: reported, never judged (#1770).
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def _stores() -> dict:
    import sqlite3

    from cherrypick.backtest import fullset, paths, settings

    vendor = paths.vendor_dir(settings.load())
    files = {"near": vendor / fullset.near_store(SYMBOL), "mid": vendor / fullset.mid_store(SYMBOL)}
    return {k: sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True) for k, p in files.items()}


def _rates():
    from cherrypick.core import treasury

    def rate_of(session: str) -> float:
        got = treasury.yield_before(session, "3m")
        if got is None or (date.fromisoformat(session) - got[0]).days > RATE_STALE_DAYS:
            raise SystemExit(f"no Treasury 3-month yield within {RATE_STALE_DAYS} days before {session}")
        return got[1] / 100.0

    return rate_of


def cmd_study(args) -> int:
    results = out_dir()
    plan = json.loads((results / "plan.json").read_text(encoding="utf-8"))["weeks"]
    if args.smoke:
        plan = plan[:SMOKE_WEEKS]
    conns = _stores()
    try:
        store = Store(conns, plan)
        with study_run.reporter(118, args.smoke) as rep:
            arms, coverage = trades(plan, store, rep, _rates())
    finally:
        for c in conns.values():
            c.close()
    doc = result_doc(arms, coverage)
    doc["inputs"] = store.fingerprint()
    doc["window"] = {
        "from": plan[0]["entry"] if plan else None,
        "through": plan[-1]["entry"] if plan else None,
    }
    return study_run.write_result(doc, smoke=args.smoke, results=results, out=args.out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--out", default=None)
    plan.set_defaults(fn=cmd_plan)
    study = sub.add_parser("study")
    study.add_argument("--out", default=None)
    study.add_argument("--smoke", action="store_true", help="run on the first weeks only")
    study.set_defaults(fn=cmd_study)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
