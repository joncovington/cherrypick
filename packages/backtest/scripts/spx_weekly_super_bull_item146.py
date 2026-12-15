"""Item 146: a video's SPX weekly super bull, put spread at the week's low, call spread at its high.

The declaration is research/items/item146.md; this script runs it. Results are derived from licensed
data and stay under the backtest results directory, never the repo.

**The rule.** Each week from `WINDOW["from"]`, on its last regular full session (the entry session) at
the `ENTRY_BAR` bar, on the next week's SPXW weekly expiry (`fullset.weekly_expiry`, at most
`NEAR_DAYS` calendar days out):

- the week's range is the highest and lowest spot of its full sessions through the entry bar, each
  bar's spot the put-call parity forward of the nearest expiry the near store holds that session, on
  the `STEP_MINUTES` grid;
- sell the put spread: short the two-sided put nearest the week's low, long the put `PUT_WIDTH` below;
- buy the call spread: short the two-sided call nearest the week's high, long the call `CALL_WIDTH`
  below it, so the call spread ends at the high;
- the put spread's short strike must sit below spot and the call spread's long strike above it, and
  the whole must open for a credit at the verdict fill, else the week is set aside (never a skip).

Two judged arms, the same entries: `hold` keeps all four legs to the expiry's cash settlement at the
stored SPX close; `stop50` also closes at the first `STEP_MINUTES` bar after entry where the position's
mark at mid has lost `STOP_SHARE` of its maximum loss (the put width less the credit), at that bar's
fill. A week a leg cannot be priced at entry is unpriced for both arms and counted.

Each fill is mid plus core's slippage (`fees.slippage_dollars`, the verdict fill) with core's fee
schedule, under `COSTS`, never the home config; halfway from mid to the natural fill is the declared
stress and mid is context. The kit's three bars judge each arm (`RULE`), Holm across the two.
Reported beside, never judged: the fills, the neighbours, each year, and each arm by MEIC's VIX band
on the entry session's prior Cboe VIX close (the IV split).

- `study`: one run over every week, written to `{results}/results.json`.
- `study --smoke`: the first `SMOKE_WEEKS` weeks, to `smoke.json`, never a verdict.

Reads `SPX-near-1m.db` (quotes 1-7 days out), `SPX-60s-full.db` (the expiry day's quotes and spot,
and the closes), Cboe's VIX closes (the IV split) and the Treasury curve (the bill).
"""

from __future__ import annotations

import argparse
import hashlib
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from cherrypick.core import calendar as cal
from cherrypick.core import chaindelta, fees, robustness, volindex
from cherrypick.core import progress as core_progress

from cherrypick.backtest.fullset import NEAR_DAYS, weekly_expiry
from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.reported import only_read, read_parts

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The kit's three bars on each arm, over one run. The stores start in 2020: one read, no split.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10000, "seed": 146},
    "delta": True,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    # A run where more than this share of the weeks taken could not be priced is no verdict.
    "coverage": {"max_skipped_share": 0.10},
}

WINDOW = {
    "symbol": "SPX",
    "near": "SPX-near-1m.db",
    "zero": "SPX-60s-full.db",
    "from": "2020-01-03",
}
ROOT = "SPXW"
ENTRY_BAR = "15:45"
STEP_MINUTES = 5
PUT_WIDTH = 10
CALL_WIDTH = 10
#: `stop50` closes once the mark at mid has lost this share of the maximum loss.
STOP_SHARE = 0.5
ARMS = ("hold", "stop50")
#: Core's cost defaults, stated so the home config cannot move a verdict.
COSTS: dict = {}
FILLS = ("model", "half", "mid")
VERDICT_FILL = "model"
#: Reported beside the verdict, never used to re-choose the declared setting. The call widths are the
#: video's wider call spreads; the stop shares bracket the video's "20% or 50% of max loss".
NEIGHBORS = {"call_width": (15, 20), "stop_share": (0.2, 0.3)}
SMOKE_WEEKS = 6
RATE_STALE_DAYS = 10
#: After the first bar of a session, the spot read keeps to strikes this far either side of the last.
SPOT_BAND = 150
ET = ZoneInfo("America/New_York")

CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the calendar
def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def full_session(d: date) -> bool:
    return cal.is_trading_day(d) and not cal.is_early_close(d)


def plan(start: str, through: str) -> tuple[list[dict], dict]:
    """Every week from `start` whose expiry is on or before `through`: its full sessions, entry and
    expiry, and each week set aside with why (from the calendar alone)."""
    weeks, aside = [], {}
    d = date.fromisoformat(start)
    friday = d + timedelta(days=(4 - d.weekday()) % 7)
    end = date.fromisoformat(through)
    while True:
        expiry = weekly_expiry(friday + timedelta(days=7))
        if expiry > end:
            break
        days = [friday - timedelta(days=i) for i in range(4, -1, -1)]
        full = [x.isoformat() for x in days if full_session(x)]
        key = friday.isoformat()
        if not full:
            aside[key] = "no full session in the week"
        elif not 1 <= (expiry - date.fromisoformat(full[-1])).days <= NEAR_DAYS:
            aside[key] = "expiry outside the near store"
        elif cal.is_early_close(expiry):
            aside[key] = "expiry on a half day"
        else:
            weeks.append({"week": key, "sessions": full, "entry": full[-1], "expiry": expiry.isoformat()})
        friday += timedelta(days=7)
    return weeks, aside


def bars_of(session: str, first: str = "09:30", last: str | None = None) -> list[str]:
    """The `STEP_MINUTES` bars of a session from `first` to `last` (the close's last bar by default)."""
    close = _minutes(cal.session_close_hhmm(date.fromisoformat(session)))
    stop = min(_minutes(last), close - STEP_MINUTES) if last else close - STEP_MINUTES
    return [_hhmm(m) for m in range(_minutes(first), stop + 1, STEP_MINUTES)]


def after_entry(week: dict) -> list[tuple[str, str]]:
    """(session, bar) the stop is watched at: from the bar after entry through the expiry's last bar
    before its close, full sessions only (a half day is never traded)."""
    out = [(week["entry"], b) for b in bars_of(week["entry"], _hhmm(_minutes(ENTRY_BAR) + STEP_MINUTES))]
    d = cal.next_trading_day(date.fromisoformat(week["entry"]))
    while d.isoformat() <= week["expiry"]:
        if full_session(d):
            out += [(d.isoformat(), b) for b in bars_of(d.isoformat())]
        d = cal.next_trading_day(d)
    return out


# --------------------------------------------------------------------------- the structure
def two_sided(q: dict | None) -> bool:
    """Quoted on both sides, a zero bid allowed."""
    return (
        bool(q)
        and q["bid"] is not None
        and q["ask"] is not None
        and q["ask"] >= q["bid"] >= 0
        and q["ask"] > 0
    )


def mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2


def spot_of(chain: dict) -> float | None:
    """The bar's spot: the expiry's put-call parity forward (the stores hold no underlying)."""
    return chaindelta.forward_from_parity(
        {"strike": k, "right": r, "bid": q["bid"], "ask": q["ask"]} for (k, r), q in chain.items()
    )


def nearest(chain: dict, right: str, point: float) -> float | None:
    """The two-sided strike of `right` nearest `point` (ties to the lower)."""
    ks = [k for (k, r), q in chain.items() if r == right and two_sided(q)]
    return min(ks, key=lambda k: (abs(k - point), k)) if ks else None


def legs_for(chain: dict, low: float, high: float, spot: float, call_width: float) -> list | dict:
    """The four legs, signed as held, or {"aside": why} / {"skip": why}."""
    sp, sc = nearest(chain, "P", low), nearest(chain, "C", high)
    if sp is None or sc is None:
        return {"skip": "no two-sided strike at the week's range"}
    lc = sc - call_width
    if not (sp < spot < lc):
        return {"aside": "the range does not straddle spot"}
    return [((sp - PUT_WIDTH, "P"), 1), ((sp, "P"), -1), ((lc, "C"), 1), ((sc, "C"), -1)]


def strikes_watched(legs: list) -> set[tuple[float, str]]:
    """The legs and every neighbour's long call, so one read serves every setting."""
    sc = legs[3][0][0]
    return {k for k, _ in legs} | {(sc - w, "C") for w in (CALL_WIDTH, *NEIGHBORS["call_width"])}


def value_mid(chain: dict, legs: list) -> float | None:
    """What the held legs are worth at mid per share (selling the longs, buying the shorts back)."""
    qs = [chain.get(k) for k, _ in legs]
    if not all(two_sided(q) for q in qs):
        return None
    return sum(n * mid(q) for q, (_, n) in zip(qs, legs, strict=True))


def slip(chain: dict, legs: list, fill: str) -> float:
    contracts = [chain[k] for k, _ in legs]
    if fill == "model":
        return fees.slippage_dollars(contracts, 1, COSTS, symbol="SPX")
    if fill == "half":
        return round(sum((q["ask"] - q["bid"]) / 4 for q in contracts) * 100.0, 2)
    return 0.0


def position_delta(chain: dict, legs: list) -> float | None:
    qs = [chain[k] for k, _ in legs]
    if any(q.get("delta") is None for q in qs):
        return None
    return sum(n * q["delta"] * 100.0 for q, (_, n) in zip(qs, legs, strict=True))


def payoff(legs: list, s: float) -> tuple[float, int]:
    """The legs' value per share at settlement `s`, and their distinct in-the-money strikes."""
    value, itm = 0.0, 0
    for (k, r), n in legs:
        v = max(0.0, s - k) if r == "C" else max(0.0, k - s)
        value += n * v
        itm += v > 0
    return value, itm


def open_position(chain: dict, legs: list, spot: float, fill: str) -> dict:
    """The entry: credit per share at mid (positive received), costs, delta, max loss; or a skip."""
    v = value_mid(chain, legs)
    if v is None:
        return {"skip": "a leg not two-sided at entry"}
    delta = position_delta(chain, legs)
    if delta is None:
        return {"skip": "a leg without a delta at entry"}
    credit = -v
    cost = fees.ic_open_fee("SPX", 1, legs=4, sell_legs=2, ndigits=4) + slip(chain, legs, fill)
    return {"legs": legs, "credit": credit, "open_cost": cost, "delta": delta, "spot": spot,
            "bp": round((PUT_WIDTH - credit) * 100.0, 2)}  # fmt: skip


def run_week(pos: dict, marks: list, expiry_close: float, *, stop_share: float | None, fill: str) -> dict:
    """One position to its exit: the first mark that has lost `stop_share` of the max loss at mid, else
    the settlement. `marks` is [(session, bar, chain, spot)] after entry."""
    legs = pos["legs"]
    if stop_share is not None:
        for session, bar, chain, spot in marks:
            v = value_mid(chain, legs)
            if v is None:
                continue
            if -(pos["credit"] + v) * 100.0 >= stop_share * pos["bp"]:
                cost = fees.ic_close_fee("SPX", 1, legs=4, sell_legs=2, ndigits=4) + slip(chain, legs, fill)
                return {"value": v, "cost": cost, "exit": f"{session} {bar}", "spot1": spot, "stopped": True}
    v, itm = payoff(legs, expiry_close)
    return {"value": v, "cost": fees.ic_expire_fee(itm), "exit": "settled", "spot1": expiry_close,
            "stopped": False}  # fmt: skip


def row(week: dict, pos: dict, out: dict, rate: float) -> dict:
    end = out["exit"][:10] if out["stopped"] else week["expiry"]
    days = max(1, (date.fromisoformat(end) - date.fromisoformat(week["entry"])).days)
    net = (pos["credit"] + out["value"]) * 100.0 - pos["open_cost"] - out["cost"]
    return {
        "date": week["entry"],
        "net": round(net, 2),
        "cost": round(pos["open_cost"] + out["cost"], 2),
        "bp": pos["bp"],
        "days": days,
        "rate": rate,
        "financed": ck.financed_delta(pos["delta"], pos["spot"], out["spot1"], pos["bp"], rate, days),
        "credit": round(pos["credit"], 4),
        "stopped": out["stopped"],
        "exit": out["exit"],
    }


# --------------------------------------------------------------------------- the stores
QUOTES_SQL = (
    "SELECT strike, right, bid, ask, delta FROM intraday_chain_quotes "
    "WHERE symbol = ? AND session = ? AND expiration = ? AND bar = ?"
)


def _right(r) -> str:
    return "C" if str(r).upper().startswith("C") else "P"


class Stores:
    """The near store (1-7 days out) and the same-day store (the expiry day), read by key; it hashes
    what was read for the result's fingerprint."""

    def __init__(self, near, zero):
        self.near, self.zero = near, zero
        self.digest = hashlib.sha256()
        self.reads = 0
        self._samples: dict[str, dict[str, int]] = {}

    def _seen(self, tag: str, chain: dict) -> dict:
        self.reads += 1
        self.digest.update(tag.encode())
        for k in sorted(chain):
            q = chain[k]
            self.digest.update(f"{k}|{q['bid']}|{q['ask']}|{q['delta']};".encode())
        return chain

    def nearest_expiry(self, session: str) -> str | None:
        got = self.near.execute(
            "SELECT MIN(expiration) FROM intraday_chain_quotes WHERE symbol = ? AND session = ? "
            "AND expiration > ?",
            (ROOT, session, session),
        ).fetchone()
        return got[0] if got else None

    def near_chain(self, session: str, expiry: str, bar: str, strikes=None, band=None) -> dict:
        sql, args = QUOTES_SQL, [ROOT, session, expiry, bar]
        if strikes is not None:
            ks = sorted({k for k, _ in strikes})
            sql += f" AND strike IN ({','.join('?' * len(ks))})"
            args += ks
        elif band is not None:
            sql += " AND strike BETWEEN ? AND ?"
            args += list(band)
        chain = {
            (float(k), _right(r)): {"bid": b, "ask": a, "delta": dl}
            for k, r, b, a, dl in self.near.execute(sql, args)
        }
        return self._seen(f"n{session}{expiry}{bar}", chain)

    def _zero_samples(self, day: str) -> dict[str, int]:
        if day not in self._samples:
            self._samples = {day: {}}
            for sid, ts in self.zero.execute(
                "SELECT id, ts FROM gex_quote_samples WHERE symbol = 'SPX' AND trade_date = ? "
                "AND expiration = ? ORDER BY ts",
                (day, day),
            ):
                self._samples[day].setdefault(datetime.fromtimestamp(ts, ET).strftime("%H:%M"), (sid, ts))
        return self._samples[day]

    def zero_chain(self, day: str, bar: str, strikes) -> tuple[dict, float | None]:
        got = self._zero_samples(day).get(bar)
        if got is None:
            return {}, None
        sid, ts = got
        ks = sorted({k for k, _ in strikes})
        chain = {
            (float(k), "C" if side == 1 else "P"): {"bid": b, "ask": a, "delta": dl}
            for side, k, b, a, dl in self.zero.execute(
                "SELECT side, strike, bid, ask, delta FROM gex_quotes WHERE sample_id = ? "
                f"AND strike IN ({','.join('?' * len(ks))})",
                (sid, *ks),
            )
        }
        spot = self.zero.execute(
            "SELECT spot FROM gex_spot_history WHERE symbol = 'SPX' AND trade_date = ? AND ts = ?", (day, ts)
        ).fetchone()
        return self._seen(f"z{day}{bar}", chain), (spot[0] if spot else None)

    def close(self, day: str) -> float | None:
        got = self.zero.execute(
            "SELECT close FROM daily_closes WHERE symbol = 'SPX' AND trade_date = ?", (day,)
        ).fetchone()
        self.digest.update(f"c{day}{got};".encode())
        return got[0] if got else None

    def fingerprint(self) -> dict:
        return {
            "stores": [WINDOW["near"], WINDOW["zero"]],
            "reads": self.reads,
            "sha256": self.digest.hexdigest(),
        }


def week_range(st: Stores, week: dict, rep=None) -> tuple[float, float] | None:
    """The week's (low, high) of the bar spots through the entry bar, or None with no spot read."""
    lo = hi = None
    for session in week["sessions"]:
        expiry = st.nearest_expiry(session)
        if expiry is None:
            continue
        last = ENTRY_BAR if session == week["entry"] else None
        spot = None
        for bar in bars_of(session, last=last):
            band = (spot - SPOT_BAND, spot + SPOT_BAND) if spot else None
            s = spot_of(st.near_chain(session, expiry, bar, band=band))
            if rep is not None:
                rep.advance("bars", current=f"{session} {bar}")
            if s is None:
                continue
            spot = s
            lo, hi = (s if lo is None else min(lo, s)), (s if hi is None else max(hi, s))
    return None if lo is None else (lo, hi)


def marks_for(st: Stores, week: dict, watched: set, rep=None) -> list:
    """[(session, bar, chain of the watched strikes, spot)] after entry, the expiry day from the
    same-day store; a bar that reads nothing is left out."""
    out = []
    for session, bar in after_entry(week):
        if session == week["expiry"]:
            chain, spot = st.zero_chain(session, bar, watched)
        else:
            chain, spot = st.near_chain(session, week["expiry"], bar, strikes=watched), None
        if chain:
            out.append((session, bar, chain, spot))
        if rep is not None:
            rep.advance("bars", current=f"{session} {bar}")
    return out


def exit_spot(st: Stores, week: dict, session: str, bar: str, spot: float | None, seen: dict, rep=None):
    """The spot at a stop: the same-day store's, else the parity forward of the expiry at that bar,
    read once a bar however many settings stop there."""
    if spot is not None:
        return spot
    if (session, bar) not in seen:
        seen[(session, bar)] = spot_of(st.near_chain(session, week["expiry"], bar))
        if rep is not None:
            rep.advance("bars", current=f"{session} {bar} stop")
    return seen[(session, bar)]


# --------------------------------------------------------------------------- the run
SETTINGS: dict[str, dict] = {"declared": {}} | {
    f"{k}={v}": {k: v} for k, vals in NEIGHBORS.items() for v in vals
}


def _rate_reader():
    from cherrypick.core import treasury

    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > RATE_STALE_DAYS:
                raise SystemExit(f"no Treasury 3-month yield within {RATE_STALE_DAYS} days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def one_week(st: Stores, week: dict, rate: float, rep=None) -> dict:
    """Every fill and setting of one week: {"rows": {(fill, setting): {arm: row}}}, or a skip/aside."""
    rng = week_range(st, week, rep)
    if rng is None:
        return {"skip": "no spot read in the week"}
    entry = st.near_chain(week["entry"], week["expiry"], ENTRY_BAR)
    spot = spot_of(entry)
    if spot is None:
        return {"skip": "no spot at the entry bar"}
    close = st.close(week["expiry"])
    if close is None:
        return {"skip": "no settlement close"}
    base = legs_for(entry, rng[0], rng[1], spot, CALL_WIDTH)
    if isinstance(base, dict):
        return base
    first = open_position(entry, base, spot, VERDICT_FILL)
    if "skip" in first:
        return first
    if first["credit"] * 100.0 - first["open_cost"] <= 0:
        return {"aside": "not a credit at the verdict fill"}
    marks = marks_for(st, week, strikes_watched(base), rep)
    out: dict = {"rows": {}, "range": rng, "spot": spot}
    stop_spots: dict = {}
    runs = [(f, "declared") for f in FILLS] + [(VERDICT_FILL, n) for n in SETTINGS if n != "declared"]
    for fill, name in runs:
        s = SETTINGS[name]
        legs = legs_for(entry, rng[0], rng[1], spot, s["call_width"]) if "call_width" in s else base
        if isinstance(legs, dict):
            continue
        pos = open_position(entry, legs, spot, fill)
        if "skip" in pos:
            continue
        got = {}
        for arm in ARMS:
            if arm == "hold" and "stop_share" in s:
                continue
            share = None if arm == "hold" else s.get("stop_share", STOP_SHARE)
            res = run_week(pos, marks, close, stop_share=share, fill=fill)
            if res["stopped"]:
                sess, bar = res["exit"].split(" ")
                res["spot1"] = exit_spot(st, week, sess, bar, res["spot1"], stop_spots, rep) or spot
            got[arm] = row(week, pos, res, rate)
        out["rows"][(fill, name)] = got
    return out


def trades(weeks: list[dict], stores: Stores, rep: core_progress.Reporter, rate=None) -> dict:
    """One run over `weeks`, a week at a time, reporting as it goes (an inner phase for its bars)."""
    rate = rate or _rate_reader()
    by_fill = {f: ({a: [] for a in ARMS}, {}) for f in FILLS}
    neighbors = {n: {a: [] for a in ARMS} for n in SETTINGS if n != "declared"}
    aside: dict[str, str] = {}
    rep.split("weeks", [WINDOW["symbol"]] * len(weeks), unit="weeks")
    for week in weeks:
        rep.phase("bars", unit="bars")
        got = one_week(stores, week, rate(week["entry"]), rep)
        rep.close_phase("bars")
        if "aside" in got:
            aside[week["week"]] = got["aside"]
        elif "skip" in got:
            for f in FILLS:
                by_fill[f][1][week["entry"]] = got["skip"]
        else:
            for (fill, name), arms in got["rows"].items():
                target = by_fill[fill][0] if name == "declared" else neighbors[name]
                for arm, r in arms.items():
                    target[arm].append(r)
        rep.advance("weeks", key=WINDOW["symbol"], current=week["week"])
    return {"by_fill": by_fill, "neighbors": neighbors, "aside": aside, "fingerprint": stores.fingerprint()}


# --------------------------------------------------------------------------- reporting
def _mean(xs: list[float], nd: int = 2) -> float | None:
    return round(statistics.fmean(xs), nd) if xs else None


def summary(rows: list[dict]) -> dict:
    nets = [r["net"] for r in rows]
    return {
        "n": len(rows),
        "mean_net": _mean(nets),
        "win_share": round(sum(n > 0 for n in nets) / len(nets), 4) if nets else None,
        "mean_financed": _mean([r["financed"] for r in rows]),
        "mean_credit": _mean([r["credit"] for r in rows], 4),
        "stopped": sum(1 for r in rows if r["stopped"]),
    }


def report(rows: list[dict]) -> dict:
    return summary(rows)


def vix_band(v: float | None) -> str:
    """MEIC's band for a VIX close, `unread` without one."""
    if v is None:
        return "unread"
    return next(name for name, top in volindex.MEIC_BANDS if v <= top)


def prior_vix(series: dict[str, float], days: list[str]) -> dict[str, float | None]:
    """Each session's last Cboe VIX close strictly before it."""
    out = {}
    for d in days:
        got = volindex.before(series, d, 1)
        out[d] = got[-1] if got else None
    return out


def by_vix_band(rows: list[dict], vix: dict[str, float | None]) -> dict[str, dict]:
    """The IV split: `summary` of the rows in each of MEIC's bands by the entry's prior VIX close."""
    groups: dict[str, list[dict]] = {name: [] for name, _ in volindex.MEIC_BANDS}
    for r in rows:
        groups.setdefault(vix_band(vix.get(r["date"])), []).append(r)
    return {name: summary(rs) for name, rs in groups.items()}


def unpriced(entries: list[str], skips: dict) -> dict:
    return {a: {"eligible": list(entries), "skipped": [d for d in entries if d in skips]} for a in ARMS}


def result_doc(arms: dict[str, list[dict]], coverage: dict | None = None) -> dict:
    """The kit's verdict block judged by RULE with each arm's `why`, and what is reported beside it."""
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 146, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def beside(doc: dict, got: dict, skips: dict, vix: dict) -> dict:
    """Fills, neighbours, the IV split, each year and the MDE, over the parts each verdict read."""
    parts = read_parts(doc)

    def seen(arm_rows: dict[str, list[dict]]) -> dict[str, list[dict]]:
        return {a: only_read(arm_rows[a], parts[a], RULE["splits"]) for a in ARMS}

    shown = seen(got["by_fill"][VERDICT_FILL][0])
    years = sorted({r["date"][:4] for rs in shown.values() for r in rs})
    return {
        "fills": {f: {a: summary(v) for a, v in seen(got["by_fill"][f][0]).items()} for f in FILLS},
        "neighbors": {
            n: {a: summary(v) for a, v in seen(r).items() if v} for n, r in got["neighbors"].items()
        },
        "by_vix_band": {a: by_vix_band(shown[a], vix) for a in ARMS},
        "by_year": {
            a: {y: summary([r for r in shown[a] if r["date"][:4] == y]) for y in years} for a in ARMS
        },
        "skips": skips,
        "planned_mde": {
            a: robustness.planned_mde([r["net"] - r["financed"] for r in shown[a]], len(shown[a]))
            for a in ARMS
        },
    }


def document(got: dict, weeks: list[dict], vix: dict, *, aside: dict | None = None) -> dict:
    """The whole result `cmd_study` writes, from `trades`' output: pure."""
    rows, skips = got["by_fill"][VERDICT_FILL]
    aside = {**(aside or {}), **got["aside"]}
    taken = [w["entry"] for w in weeks if w["week"] not in got["aside"]]
    doc = result_doc(rows, coverage=unpriced(taken, skips))
    doc["window"] = {
        **WINDOW,
        "through": weeks[-1]["expiry"] if weeks else None,
        "splits": RULE["splits"],
        "weeks": len(weeks),
        "set_aside": {why: sum(1 for w in aside.values() if w == why) for why in sorted(set(aside.values()))},
    }
    doc["beside"] = beside(doc, got, skips, vix)
    doc["inputs"] = got["fingerprint"]
    return doc


def rows_file(got: dict, doc: dict) -> list[dict]:
    w = doc["window"]
    return kit_rows.lines(
        study="item146",
        block=doc,
        inputs=doc["inputs"],
        by_fill={f: got["by_fill"][f][0] for f in FILLS},
        verdict_fill=VERDICT_FILL,
        judged={"from": w["from"], "through": w["through"]},
    )


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item146"
    d.mkdir(parents=True, exist_ok=True)
    return d


def cmd_study(args) -> int:
    import sqlite3

    from cherrypick.backtest import licensing, paths, settings

    s = settings.load(None)
    if not licensing.status(s)["active"]:
        raise SystemExit("the vendor's licence does not allow new work: item 146 reads its stores")
    series = volindex.closes("VIX")
    if not series:
        raise SystemExit("no Cboe VIX history in the market files: item 146 reports its IV split from it")
    vendor = paths.vendor_dir(s)
    near = sqlite3.connect(f"file:{vendor / WINDOW['near']}?mode=ro", uri=True)
    zero = sqlite3.connect(f"file:{vendor / WINDOW['zero']}?mode=ro", uri=True)
    try:
        through = zero.execute("SELECT MAX(trade_date) FROM daily_closes WHERE symbol = 'SPX'").fetchone()[0]
        if through is None:
            raise SystemExit("the same-day store holds no SPX closes")
        weeks, aside = plan(WINDOW["from"], through)
        if args.smoke:
            weeks = weeks[:SMOKE_WEEKS]
        with study_run.reporter(146, args.smoke) as rep:
            got = trades(weeks, Stores(near, zero), rep)
    finally:
        near.close()
        zero.close()
    vix = prior_vix(series, [w["entry"] for w in weeks])
    doc = document(got, weeks, vix, aside=aside)
    done = study_run.write_result(doc, smoke=args.smoke, results=out_dir(), out=args.out)
    kit_rows.write(Path(args.out).parent if args.out else out_dir(), rows_file(got, doc), smoke=args.smoke)
    return done


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("study")
    p.add_argument("--out", default=None)
    p.add_argument("--smoke", action="store_true", help=f"the first {SMOKE_WEEKS} weeks")
    p.set_defaults(fn=cmd_study)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
